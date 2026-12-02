"""Screen opening-conditioned strategy on matched corrected Catan boards."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.strategy_controller import (
    PORTFOLIOS,
    LinearSelector,
    StrategyPolicy,
    opening_geometry,
)
from tools.race_teacher_study import _interval, _source, _write

FIXED = ("raw", *PORTFOLIOS)
EXPLORE = tuple(range(169020000, 169020012))
TRAIN = tuple(range(169020020, 169020036))
FRESH = tuple(range(169020100, 169020112))
FEATURES = ("production_edge", "expansion_access")
LINEUP = ("heuristic",) * 3


class _Actor:
    def __init__(self, goal):
        self.name = goal if isinstance(goal, str) else "selector"
        self.policy = PublicTurnPlannerPolicy() if goal == "raw" else StrategyPolicy(goal)
        self.opening = None
        self.portfolio = None
        self.outcomes = []

    def eval(self):
        return self

    def modules(self):
        return ()

    def act(self, view, memory=None, *, deterministic=True):
        if self.name == "raw":
            action = self.policy.act(view)
            if self.opening is None and view.context.kind in ("TURN", "PLAY_TURN"):
                self.opening = opening_geometry(view)
                self.portfolio = "raw"
        else:
            action, memory = self.policy.act(view, memory, deterministic=deterministic)
            if memory is not None:
                self.opening, self.portfolio = memory.opening, memory.portfolio
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("portfolio returned an action outside the exact current menu")
        return action, memory

    def record(self, row):
        if self.opening is None or self.portfolio is None:
            raise ValueError("missing opening geometry")
        self.outcomes.append(
            {
                **row,
                "opening": {key: getattr(self.opening, key) for key in FEATURES},
                "portfolio": self.portfolio,
            }
        )
        self.opening = self.portfolio = None


def _board(job):
    board, roster, out = job
    rows = []
    for arm, goal in roster.items():
        actor = _Actor(goal)
        result = evaluate_blocks(
            actor,
            board_seeds=[board],
            candidate="graph",
            opponent_lineup=LINEUP,
            no_offers=True,
            corrected_topology=True,
            on_game_end=actor.record,
        )
        if result["unresolved_games"] or len(actor.outcomes) != 4:
            raise ValueError(f"incomplete four-seat board {board}, arm {arm}")
        rows.extend({"arm": arm, **row} for row in actor.outcomes)
    _validate_panel([board], rows, roster)
    _write(Path(out) / f"board-{board}.json", rows)
    return rows


def _validate_panel(boards, rows, roster):
    keys = {(arm, board, seat) for arm in roster for board in boards for seat in range(4)}
    keyed = {(r["arm"], r["board_seed"], r["seat"]): r for r in rows}
    if len(rows) != len(keys) or keyed.keys() != keys:
        raise ValueError("all arms must complete the same four seats on each board")
    openings = {}
    for row in rows:
        if (
            not row["terminated"]
            or row["truncated"]
            or type(row["won"]) is not bool
            or row["offers"]
            or row["trade_responses"]
        ):
            raise ValueError("each game must terminate normally with no domestic offers")
        key = row["board_seed"], row["seat"]
        if openings.setdefault(key, row["opening"]) != row["opening"]:
            raise ValueError("the opening context differs on a matched board and seat")
    return keyed


def _best(keys, keyed):
    # Fixed ordering makes ties independent of the data held out in each fold.
    keys = tuple(keys)
    return max(PORTFOLIOS, key=lambda arm: sum(keyed[arm, *key]["won"] for key in keys))


def screen(boards, rows):
    """Cross-fit two predeclared binary rules by leaving out whole boards."""
    keyed = {(r["arm"], r["board_seed"], r["seat"]): r for r in rows}
    cases = [(board, seat) for board in boards for seat in range(4)]
    opening = {key: keyed["raw", *key]["opening"] for key in cases}
    fixed = _best(cases, keyed)
    values = {}
    for feature in FEATURES:
        groups = [
            tuple(key for key in cases if (opening[key][feature] >= 0) == sign)
            for sign in (False, True)
        ]
        best_by_group = [_best(group, keyed) for group in groups]
        diffs, contextual_wins, comparator_wins = [], 0, 0
        for board in boards:
            training = [key for key in cases if key[0] != board]
            comparator = _best(training, keyed)
            rule = [_best((key for key in group if key[0] != board), keyed) for group in groups]
            fold_context = sum(
                keyed[rule[opening[board, seat][feature] >= 0], board, seat]["won"]
                for seat in range(4)
            )
            fold_fixed = sum(keyed[comparator, board, seat]["won"] for seat in range(4))
            contextual_wins += fold_context
            comparator_wins += fold_fixed
            diffs.append(fold_context - fold_fixed)
        qualifies = (
            min(map(len, groups)) >= 12
            and len(set(best_by_group)) == 2
            and sum(diffs) >= 4
            and sum(delta > 0 for delta in diffs) >= 3
        )
        values[feature] = {
            "qualified": qualifies,
            "contextual_wins": contextual_wins,
            "cross_fit_fixed_wins": comparator_wins,
            "extra_wins": sum(diffs),
            "board_win_deltas": diffs,
            "groups": [
                {
                    "n": len(group),
                    "best": best,
                    "wins": {arm: sum(keyed[arm, *key]["won"] for key in group) for arm in FIXED},
                }
                for group, best in zip(groups, best_by_group, strict=True)
            ],
        }
    qualified = [feature for feature in FEATURES if values[feature]["qualified"]]
    return {
        "features": values,
        "qualified_feature": max(qualified, key=lambda f: values[f]["extra_wins"], default=None),
        "best_fixed": fixed,
        "oracle_wins": sum(any(keyed[arm, *key]["won"] for arm in PORTFOLIOS) for key in cases),
    }


def _panel(boards, roster, out, workers, pool):
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "intent.json",
        {
            "boards": list(boards),
            "roster": {
                name: goal.weights if isinstance(goal, LinearSelector) else goal
                for name, goal in roster.items()
            },
            "source": _source(),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "corrected_topology": True,
            "no_offers": True,
            "lineup": LINEUP,
            "workers": workers,
        },
    )
    rows = []
    for board_rows in pool.map(_board, [(board, roster, str(out)) for board in boards]):
        rows.extend(board_rows)
        print(
            f"{out.name} board {board_rows[0]['board_seed']} resolved {len(board_rows)} games",
            flush=True,
        )
    keyed = _validate_panel(boards, rows, roster)
    counts = {arm: Counter() for arm in roster}
    selections = {arm: Counter() for arm in roster}
    by_arm = {
        arm: [keyed[arm, board, seat] for board in boards for seat in range(4)] for arm in roster
    }
    for row in rows:
        counts[row["arm"]].update(row["action_kind_counts"])
        selections[row["arm"]][row["portfolio"]] += 1
    summary = {
        "games_per_arm": 4 * len(boards),
        "wins": {arm: sum(row["won"] for row in games) for arm, games in by_arm.items()},
        "mean_vp": {
            arm: sum(row["victory_points"] for row in games) / len(games)
            for arm, games in by_arm.items()
        },
        "action_kinds": {arm: dict(value) for arm, value in counts.items()},
        "portfolio_counts": {arm: dict(value) for arm, value in selections.items()},
    }
    primary = "selector" if "selector" in roster else "raw" if "raw" in roster else "plus"
    summary["paired"] = {}
    for control in roster:
        if primary != control:
            diffs = [
                sum(
                    keyed[primary, board, seat]["won"] - keyed[control, board, seat]["won"]
                    for seat in range(4)
                )
                for board in boards
            ]
            summary["paired"][f"{primary}_vs_{control}"] = {
                "extra_wins": sum(diffs),
                "board_deltas": diffs,
                "board_interval": _interval(diffs) if len(boards) >= 8 else None,
            }
    return summary, rows


def _initial_selector(screening):
    feature = screening["qualified_feature"]
    low, high = (group["best"] for group in screening["features"][feature]["groups"])
    axis = FEATURES.index(feature) + 1
    weights = []
    for arm in PORTFOLIOS:
        row = [-0.40, 0.0, 0.0]
        if arm in (low, high):
            row[0] = 0.000001 if arm == high else -0.000001
            row[axis] = 0.65 if arm == high else -0.65
        weights.append(tuple(row))
    return LinearSelector(tuple(weights))


def _shift(selector, direction, factor):
    return LinearSelector(
        tuple(
            tuple(max(-2, min(2, v + factor * d)) for v, d in zip(row, delta, strict=True))
            for row, delta in zip(selector.weights, direction, strict=True)
        )
    )


def _train(selector, out, workers, pool):
    rng = random.Random(20261202)
    reports = []
    for offset in range(0, len(TRAIN), 4):
        direction = tuple(tuple(rng.choice((-1, 1)) for _ in range(3)) for _ in PORTFOLIOS)
        radius = 0.30
        roster = {
            "plus": _shift(selector, direction, radius),
            "minus": _shift(selector, direction, -radius),
        }
        cohort = TRAIN[offset : offset + 4]
        result, _ = _panel(cohort, roster, out / f"train-{offset // 4}", workers, pool)
        delta = result["wins"]["plus"] - result["wins"]["minus"]
        rate_gradient = delta / (2 * radius * result["games_per_arm"])
        selector = _shift(selector, direction, 0.5 * rate_gradient)
        reports.append({**result, "next_weights": selector.weights, "training_seeds": cohort})
    _write(out / "train.json", reports)
    return selector


def run(out, workers):
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        result, rows = _panel(EXPLORE, {arm: arm for arm in FIXED}, out / "explore", workers, pool)
        screening = screen(EXPLORE, rows)
        _write(out / "explore.json", {**result, "screen": screening})
        print(json.dumps({"wins": result["wins"], "screen": screening}), flush=True)
        if feature := screening["qualified_feature"]:
            selector = _train(_initial_selector(screening), out, workers, pool)
            _write(out / "frozen.json", {"feature": feature, "weights": selector.weights})
            best = screening["best_fixed"]
            fresh, _ = _panel(
                FRESH,
                {"selector": selector, best: best, "raw": "raw"},
                out / "fresh",
                workers,
                pool,
            )
            _write(out / "fresh.json", fresh)
            print(json.dumps({"fresh": fresh["wins"], "paired": fresh["paired"]}), flush=True)
    _write(
        out / "status.json",
        {"elapsed_seconds": time.monotonic() - started, "qualified_feature": feature},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
