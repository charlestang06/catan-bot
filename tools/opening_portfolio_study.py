"""Fit and replay a post-setup selector on complete corrected Catan boards."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from colonist_rl.evaluation import evaluate_blocks, validate_seed_splits
from colonist_rl.opening_portfolios import (
    ARMS,
    FEATURE_NAMES,
    RIDGE_PENALTY,
    OpeningPortfolio,
    OpeningSelector,
    fit_opening_selector,
    opening_features,
)
from colonist_rl.simulator import corrected_game, require_corrected_game
from colonist_rl.training import _MatchDriver
from tools.race_teacher_study import _interval, _sha, _source, _write

TRAIN = tuple(range(169170000, 169170016))
FRESH = tuple(range(169170100, 169170112))
LINEUP = ("heuristic",) * 3
SETUP = frozenset(("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"))
AWARDS = ("has_longest_road", "has_largest_army")
PROBE = (169170099,)


def _setup(board_seed, seat):
    game = corrected_game()
    game.reset(seed=board_seed)
    require_corrected_game(game)
    driver = _MatchDriver(game, seat, board_seed, opponent_lineup=LINEUP)
    raw = OpeningPortfolio("raw")
    actions = []
    while (view := driver.view).context.kind in SETUP:
        if view.player_id == seat:
            action = raw.act(view)
            actions.append((view.context.version, asdict(action)))
        else:
            action = driver.opponent_action()
        driver.step(action)
    opening = game.observe(seat)
    expected = {
        "setup_actions": actions,
        "buildings": tuple((b.vertex, b.owner) for b in opening.buildings),
        "roads": tuple((r.edge, r.owner) for r in opening.roads),
        "features": opening_features(opening),
    }
    if len(actions) != 4 or len(opening.buildings) != 8 or len(opening.roads) != 8:
        raise ValueError("the opening did not complete the standard snake setup")
    return expected


class _Actor:
    def __init__(self, arm, setups, selector):
        self.arm = arm
        self.setups = setups
        self.selector = selector
        self.policies = {name: OpeningPortfolio(name) for name in ARMS}
        self.rows = []
        self._reset_game()

    def _reset_game(self):
        self.setup_actions = []
        self.trace = []
        self.chosen = None
        self.earned = {}
        self.coverage = Counter()
        self.last = None

    def eval(self):
        return self

    def modules(self):
        return ()

    def act(self, view, memory=None, *, deterministic=True):
        setup = self.setups[view.player_id]
        if view.context.kind in SETUP:
            action = self.policies["raw"].act(view)
            self.setup_actions.append((view.context.version, asdict(action)))
        else:
            if self.chosen is None:
                if self.setup_actions != setup["setup_actions"]:
                    raise ValueError("focal setup differs from the matched replay")
                if not (
                    set(setup["buildings"]) <= {(b.vertex, b.owner) for b in view.buildings}
                    and set(setup["roads"]) <= {(r.edge, r.owner) for r in view.roads}
                ):
                    raise ValueError("board setup differs from the matched replay")
                self.chosen = (
                    self.selector.select(setup["features"]) if self.arm == "selector" else self.arm
                )
            action = self.policies[self.chosen].act(view)
        if not any(action is a for a in view.legal_actions):
            raise ValueError("action escaped the original legal menu")
        self.trace.append((view.context.version, len(view.legal_actions), asdict(action)))
        return action, memory

    def record_step(self, step):
        before_view = step.before
        menu = {a.kind for a in before_view.legal_actions}
        if step.action.kind == "ROLL":
            self.coverage["rolls"] += 1
        if len(before_view.legal_actions) > 1 and "END_TURN" in menu:
            self.coverage["post_roll_non_forced"] += 1
            for kind in ("BUILD_ROAD", "BUILD_CITY", "BUY_DEVELOPMENT_CARD", "MARITIME_TRADE"):
                if kind in menu:
                    self.coverage[f"menu_has_{kind}"] += 1
                    if step.action.kind == kind:
                        self.coverage[f"selected_{kind}"] += 1
        expected = step.before.player_id
        after = next(p for p in step.after.players if p.player_id == expected)
        before = next(p for p in step.before.players if p.player_id == expected)
        for award in AWARDS:
            if award not in self.earned and (getattr(before, award) or getattr(after, award)):
                self.earned[award] = {
                    "at_version": step.before.context.version,
                    "action": asdict(step.action),
                    "road_length": after.longest_road,
                    "played_knights": after.played_knights,
                }
        self.last = {
            "kind": step.action.kind,
            "target": step.action.target,
            "victory_points": step.after.own_victory_points,
            "private_vp_cards": step.after.development[-1],
            "longest_road": after.longest_road,
            "played_knights": after.played_knights,
            "cities": sum(b.level == 2 and b.owner == expected for b in step.after.buildings),
            **{award: getattr(after, award) for award in AWARDS},
        }

    def record_game(self, row):
        if self.chosen is None or self.last is None:
            raise ValueError("missing opening or focal decision data")
        self.rows.append(
            {
                **row,
                "arm": self.arm,
                "opening": self.setups[row["seat"]],
                "chosen": self.chosen,
                "focal_trace_sha256": _sha(self.trace),
                "awards_observed": self.earned,
                "coverage": dict(self.coverage),
                "after_last_focal_action": self.last,
            }
        )
        self._reset_game()


def _board(job):
    seed, out, selector = job
    setups = {seat: _setup(seed, seat) for seat in range(4)}
    rows = []
    for arm in (*ARMS, "selector") if selector is not None else ARMS:
        actor = _Actor(arm, setups, selector)
        summary = evaluate_blocks(
            actor,
            board_seeds=[seed],
            candidate="graph",
            opponent_lineup=LINEUP,
            no_offers=True,
            corrected_topology=True,
            on_game_end=actor.record_game,
            on_candidate_step=actor.record_step,
        )
        if summary["unresolved_games"] or len(actor.rows) != 4:
            raise ValueError(f"incomplete four-seat board {seed}, arm {arm}")
        rows.extend(actor.rows)
    if selector is not None:
        _audit_selected(rows)
    _write(Path(out) / f"board-{seed}.json", rows)
    return rows


def _keyed(boards, rows, arms):
    keys = {(arm, board, seat) for arm in arms for board in boards for seat in range(4)}
    keyed = {(row["arm"], row["board_seed"], row["seat"]): row for row in rows}
    if len(rows) != len(keys) or keyed.keys() != keys:
        raise ValueError("incomplete matched four-seat panel")
    for row in rows:
        if (
            not row["terminated"]
            or row["truncated"]
            or type(row["won"]) is not bool
            or row["offers"]
            or row["trade_responses"]
        ):
            raise ValueError("games must end with a definitive winner and no domestic offers")
        if keyed["raw", row["board_seed"], row["seat"]]["opening"] != row["opening"]:
            raise ValueError("opening changed across matched arms")
    return keyed


def _stable(row):
    return {key: val for key, val in row.items() if "latency" not in key and key != "arm"}


def _audit_selected(rows):
    keyed = {(r["arm"], r["board_seed"], r["seat"]): r for r in rows}
    for (arm, board, seat), actual in keyed.items():
        if arm == "selector":
            expected = keyed[actual["chosen"], board, seat]
            if _stable(actual) != _stable(expected):
                differing = [k for k, v in _stable(actual).items() if v != _stable(expected).get(k)]
                raise ValueError(f"selected policy diverged at {board}/{seat}: {differing}")


def _panel(pool, boards, out, selector):
    out.mkdir()
    rows = []
    for block in pool.map(_board, [(board, str(out), selector) for board in boards]):
        rows.extend(block)
        print(f"{out.name} board {block[0]['board_seed']} resolved {len(block)} games", flush=True)
    return rows


def _training_rows(boards, keyed):
    return (
        [keyed["raw", board, seat]["opening"]["features"] for board in boards for seat in range(4)],
        [
            tuple(keyed[arm, board, seat]["won"] for arm in ARMS)
            for board in boards
            for seat in range(4)
        ],
    )


def _best_fixed(boards, keyed):
    return max(ARMS, key=lambda arm: sum(keyed[arm, b, s]["won"] for b in boards for s in range(4)))


def _train_diagnostic(boards, keyed):
    rows = []
    for held_out in boards:
        training = tuple(board for board in boards if board != held_out)
        selector = fit_opening_selector(*_training_rows(training, keyed))
        fixed = _best_fixed(training, keyed)
        for seat in range(4):
            chosen = selector.select(keyed["raw", held_out, seat]["opening"]["features"])
            rows.append(
                (
                    chosen,
                    keyed[chosen, held_out, seat]["won"],
                    keyed[fixed, held_out, seat]["won"],
                )
            )
    return {
        "selector_wins": sum(won for _, won, _ in rows),
        "fixed_wins": sum(won for _, _, won in rows),
        "selection_counts": dict(Counter(chosen for chosen, _, _ in rows)),
    }


def _summary(boards, rows, primary, fixed):
    arms = (*ARMS, "selector") if primary == "selector" else ARMS
    keyed = _keyed(boards, rows, arms)
    primary_row = {}
    stats = {}
    for arm in arms:
        games = [keyed[arm, b, s] for b in boards for s in range(4)]
        actions, coverage = Counter(), Counter()
        for game in games:
            actions.update(game["action_kind_counts"])
            coverage.update(game["coverage"])
        wins = [game for game in games if game["won"]]
        stats[arm] = {
            "wins": len(wins),
            "mean_vp": sum(g["victory_points"] for g in games) / len(games),
            "actions": dict(actions),
            "coverage": dict(coverage),
            "awards_observed": {
                award: sum(award in g["awards_observed"] for g in games) for award in AWARDS
            },
            "awards_on_win": {
                award: sum(g["after_last_focal_action"][award] for g in wins) for award in AWARDS
            },
            "winning_actions": dict(Counter(g["after_last_focal_action"]["kind"] for g in wins)),
            "arm_choices": dict(Counter(g["chosen"] for g in games)),
            "wins_by_chosen_arm": dict(Counter(g["chosen"] for g in wins)),
        }
        if arm == primary:
            primary_row = games
    contrasts = {}
    for control in arms:
        if control != primary:
            deltas = [
                sum(
                    keyed[primary, board, seat]["won"] - keyed[control, board, seat]["won"]
                    for seat in range(4)
                )
                for board in boards
            ]
            contrasts[control] = {
                "extra_wins": sum(deltas),
                "win_rate_difference": sum(deltas) / (len(boards) * 4),
                "board_interval": _interval(deltas) if len(boards) >= 8 else None,
                "board_deltas": deltas,
                "win_flips": sum(
                    g["won"] and not keyed[control, g["board_seed"], g["seat"]]["won"]
                    for g in primary_row
                ),
                "loss_flips": sum(
                    not g["won"] and keyed[control, g["board_seed"], g["seat"]]["won"]
                    for g in primary_row
                ),
            }
    return {
        "games_per_arm": len(boards) * 4,
        "training_best_fixed": fixed,
        "arms": stats,
        "paired": contrasts,
    }


def _forecast_metrics(boards, rows, selector):
    keyed = _keyed(boards, rows, (*ARMS, "selector"))
    features, wins = _training_rows(boards, keyed)
    forecast = [selector.forecast(x) for x in features]
    model = base = 0.0
    for predictions, outcomes in zip(forecast, wins, strict=True):
        model += sum(
            (min(1, max(0, p)) - y) ** 2 for p, y in zip(predictions, outcomes, strict=True)
        )
        base += sum((p - y) ** 2 for p, y in zip(selector.intercept, outcomes, strict=True))
    count = len(features) * len(ARMS)
    return {"labels": count, "brier": model / count, "training_arms_means_brier": base / count}


def run(out, workers, *, probe=False):
    train, fresh = (PROBE, ()) if probe else (TRAIN, FRESH)
    if not probe:
        validate_seed_splits(train, fresh, PROBE)
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    _write(
        out / "intent.json",
        {
            "train_boards": train,
            "fresh_boards": fresh,
            "arms": ARMS,
            "lineup": LINEUP,
            "feature_names": FEATURE_NAMES,
            "ridge_penalty": RIDGE_PENALTY,
            "corrected_topology": True,
            "no_offers": True,
            "workers": workers,
            "source": _source(),
            "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        },
    )
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = _panel(pool, train, out / "train", None)
        keyed = _keyed(train, rows, ARMS)
        fixed = _best_fixed(train, keyed)
        selector = fit_opening_selector(*_training_rows(train, keyed))
        train_report = _summary(train, rows, "raw", fixed)
        if len(train) > 1:
            train_report["leave_one_board_out"] = _train_diagnostic(train, keyed)
        _write(out / "train.json", train_report)
        print(
            f"training wins {[(arm, v['wins']) for arm, v in train_report['arms'].items()]}",
            flush=True,
        )
        _write(out / "frozen.json", {"selector": asdict(selector), "training_best_fixed": fixed})
        frozen = json.loads((out / "frozen.json").read_text())
        selector = OpeningSelector(**frozen["selector"])
        if fresh:
            rows = _panel(pool, fresh, out / "fresh", selector)
            report = _summary(fresh, rows, "selector", frozen["training_best_fixed"])
            report["forecast"] = _forecast_metrics(fresh, rows, selector)
            _write(out / "fresh.json", report)
            replay = _panel(pool, fresh[:1], out / "replay", selector)
            first_board = [r for r in rows if r["board_seed"] == fresh[0]]
            if any(_stable(a) != _stable(b) for a, b in zip(replay, first_board, strict=True)):
                raise ValueError("independent complete board replay diverged")
            _write(
                out / "audit.json",
                {
                    "selector_traces_equal_to_chosen_fixed": 4 * len(fresh),
                    "complete_games_repeated": len(replay),
                    "replay_board": fresh[0],
                },
            )
            print(
                f"holdout wins {[(arm, v['wins']) for arm, v in report['arms'].items()]}",
                flush=True,
            )
    _write(out / "status.json", {"elapsed_seconds": time.monotonic() - started})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, probe=args.probe)


if __name__ == "__main__":
    main()
