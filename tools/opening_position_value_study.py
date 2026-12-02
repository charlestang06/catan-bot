"""Learn an opening value ranker from exact setup branches and complete games."""

from __future__ import annotations

import argparse
import hashlib
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean, quantiles
from time import perf_counter

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.opening_position_value import (
    FEATURE_NAMES,
    OpeningEstimator,
    fit_opening_estimator,
    opening_slate,
    setup_stage,
)
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from tools.race_teacher_study import _interval
from tools.turn_win_study import _action, _driver, _step, _write

TRAIN = tuple(range(169180000, 169180024))
HOLDOUT = tuple(range(169180100, 169180116))
ARMS = ("raw", "recipe", "learned")


def _play(driver, raw, arm="raw", estimator=None, first=None, audit_setup=False):
    choices = []
    result = _step(driver, first) if first is not None else None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        if view.player_id != driver.learner:
            result = _step(driver, driver.opponent_action())
            continue
        start = perf_counter()
        incumbent = _action(view, raw.act(view))
        action = incumbent
        if audit_setup and (stage := setup_stage(view)) is not None:
            elapsed = (perf_counter() - start) * 1_000
            slate = opening_slate(view, incumbent)
            if arm == "recipe":
                action = max(slate, key=lambda candidate: candidate.recipe_score).action
            elif arm == "learned":
                index = estimator.best_index(stage, (c.features for c in slate))
                action = slate[index].action
            _action(view, action)
            if arm != "raw":
                elapsed = (perf_counter() - start) * 1_000

            choices.append(
                {
                    "version": view.context.version,
                    "stage": stage,
                    "incumbent": incumbent.target,
                    "selected": action.target,
                    "setup_decision_ms": elapsed,
                    "slate": [asdict(candidate) for candidate in slate],
                    "ranker_values": [estimator.value(stage, c.features) for c in slate],
                    "visible_state": observation_to_dict(replace(view, bank=None, beliefs=())),
                }
            )
        result = _step(driver, action)
    if not result.terminated or result.truncated or result.winner is None or driver.offers:
        raise RuntimeError("opening study requires a full resolved game without domestic offers")
    focal = driver.env.observe(driver.learner)
    return {
        "winner": result.winner,
        "won": result.winner == driver.learner,
        "focal_vp": focal.own_victory_points,
        "steps": driver.env.version,
        "choices": choices,
    }


def _capture_job(job):
    seed, seat = job
    driver = _driver(seed, seat)
    raw = PublicTurnPlannerPolicy()
    checkpoints = []
    while len(checkpoints) < 2:
        view = driver.view
        if view.player_id == seat:
            action = _action(view, raw.act(view))
            if (stage := setup_stage(view)) is not None:
                checkpoints.append((deepcopy(driver), view, stage, opening_slate(view, action)))
        else:
            action = driver.opponent_action()
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise RuntimeError("game ended before the focal player completed setup")

    groups = []
    for checkpoint, view, stage, slate in checkpoints:
        candidates = []
        for candidate in slate:
            branch = deepcopy(checkpoint)
            branch_action = next(a for a in branch.view.legal_actions if a == candidate.action)
            terminal = _play(branch, raw, first=branch_action)
            del terminal["choices"]
            candidates.append({**asdict(candidate), **terminal})
        groups.append(
            {
                "stage": stage,
                "visible_state": observation_to_dict(replace(view, bank=None, beliefs=())),
                "candidates": candidates,
            }
        )
    if any(
        groups[0]["candidates"][0][k] != groups[1]["candidates"][0][k]
        for k in ("winner", "focal_vp", "steps")
    ):
        raise RuntimeError("incumbent continuations failed exact replay across setup roots")
    return {"board": seed, "seat": seat, "groups": groups, "backend": driver.env.backend_version}


def _training_rows(packets):
    rows = []
    for packet in packets:
        for group in packet["groups"]:
            candidates = group["candidates"]
            features = np.asarray([c["features"] for c in candidates])
            utility = np.asarray([c["won"] + 0.25 * c["focal_vp"] / 10 for c in candidates])
            rows.append((group["stage"], features, utility))
    return rows


def _cross_fit(packets):
    """Estimate logged action ranking out of board, separately from live play."""
    summary = {
        str(stage): {arm: {"wins": 0, "picks": 0, "regret": 0.0} for arm in ARMS}
        for stage in (1, 2)
    }
    for board in TRAIN:
        model = fit_opening_estimator(_training_rows(p for p in packets if p["board"] != board))
        for packet in packets:
            if packet["board"] != board:
                continue
            for group in packet["groups"]:
                stage = group["stage"]
                candidates = group["candidates"]
                picked = {
                    "raw": 0,
                    "recipe": max(
                        range(len(candidates)), key=lambda i: candidates[i]["recipe_score"]
                    ),
                    "learned": model.best_index(stage, (c["features"] for c in candidates)),
                }
                utility = [c["won"] + 0.25 * c["focal_vp"] / 10 for c in candidates]
                for arm, i in picked.items():
                    row = summary[str(stage)][arm]
                    row["picks"] += 1
                    row["wins"] += candidates[i]["won"]
                    row["regret"] += max(utility) - utility[i]
    for stage in summary.values():
        for row in stage.values():
            row["regret"] /= row["picks"]
    return summary


def _live_job(job):
    seed, seat, weights = job
    estimator = OpeningEstimator(weights)
    rows = []
    for arm in ARMS:
        driver = _driver(seed, seat)
        row = _play(driver, PublicTurnPlannerPolicy(), arm, estimator, audit_setup=True)
        if [choice["stage"] for choice in row["choices"]] != [1, 2]:
            raise RuntimeError("holdout must take both focal setup settlements")
        rows.append({"board": seed, "seat": seat, "arm": arm, **row})
    return rows


def summarize(rows):
    keyed = {(row["board"], row["seat"], row["arm"]): row for row in rows}
    expected = {(seed, seat, arm) for seed in HOLDOUT for seat in range(4) for arm in ARMS}
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("opening study requires a complete holdout panel")
    result = {"holdout_boards": HOLDOUT, "arms": {}, "contrasts": {}}
    for arm in ARMS:
        games = [row for row in rows if row["arm"] == arm]
        choices = [choice for game in games for choice in game["choices"]]
        latency = [choice["setup_decision_ms"] for choice in choices]
        result["arms"][arm] = {
            "wins": sum(row["won"] for row in games),
            "games": len(games),
            "mean_final_vp": mean(row["focal_vp"] for row in games),
            "mean_site_pips": [
                mean(
                    next(
                        c["features"][FEATURE_NAMES.index("site_pips")]
                        for c in choice["slate"]
                        if c["action"]["target"] == choice["selected"]
                    )
                    for choice in choices
                    if choice["stage"] == stage
                )
                for stage in (1, 2)
            ],
            "changed_settlements_by_stage": [
                sum(c["selected"] != c["incumbent"] for c in choices if c["stage"] == stage)
                for stage in (1, 2)
            ],
            "p95_setup_scoring_ms": quantiles(latency, n=100, method="inclusive")[94],
        }
    for treatment, control in (("learned", "raw"), ("learned", "recipe"), ("recipe", "raw")):
        paired = [
            [
                int(keyed[seed, seat, treatment]["won"]) - int(keyed[seed, seat, control]["won"])
                for seat in range(4)
            ]
            for seed in HOLDOUT
        ]
        deltas = [sum(board) for board in paired]
        result["contrasts"][f"{treatment}_minus_{control}"] = {
            "wins_gained": sum(delta > 0 for board in paired for delta in board),
            "wins_lost": sum(delta < 0 for board in paired for delta in board),
            "point_estimate": sum(deltas) / (4 * len(deltas)),
            "board_bootstrap_95": _interval(deltas),
        }
    return result


def _source_binding():
    root = Path(__file__).resolve().parents[1]
    paths = (
        "src/colonist_rl/planner/opening_position_value.py",
        "src/colonist_rl/successor_features.py",
        "src/colonist_rl/planner/public_turn_planner.py",
        "src/colonist_rl/simulator.py",
        "src/colonist_rl/training.py",
        "src/colonist_rl/opponents.py",
        "tools/opening_position_value_study.py",
        "tools/turn_win_study.py",
        "tools/race_teacher_study.py",
        "uv.lock",
    )
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in paths}


def run(out, workers):
    out.mkdir(parents=True, exist_ok=False)
    (out / "training").mkdir()
    (out / "holdout").mkdir()
    jobs = tuple(
        (board, (offset + extra) % 4) for offset, board in enumerate(TRAIN) for extra in (0, 2)
    )
    sources = _source_binding()
    _write(
        out / "protocol.json",
        {
            "train_assignments": jobs,
            "holdout_boards": HOLDOUT,
            "arms": ARMS,
            "workers": workers,
            "features": FEATURE_NAMES,
            "source_sha256": sources,
            "lineup": ["heuristic"] * 3,
            "domestic_offers": False,
            "live_choices": "only two setup settlement targets; all roads and later decisions use raw",
            "target": "terminal focal win indicator + 0.25 * final known focal VP / 10",
        },
    )
    packets = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for packet in pool.map(_capture_job, jobs):
            _write(out / "training" / f"{packet['board']}-{packet['seat']}.json", packet)
            packets.append(packet)
            if len(packets) % 8 == 0:
                print(
                    f"Training matched setup trajectories: {len(packets)}/{len(jobs)}", flush=True
                )

        estimator = fit_opening_estimator(_training_rows(packets))
        assert sources == _source_binding()
        _write(out / "frozen-model.json", {"feature_names": FEATURE_NAMES, **asdict(estimator)})
        _write(
            out / "train-diagnostics.json",
            {
                "stage_cross_fit": _cross_fit(packets),
                "menus": sum(len(p["groups"]) for p in packets),
                "complete_branches": sum(
                    len(g["candidates"]) for p in packets for g in p["groups"]
                ),
            },
        )
        print("Froze placement model before holdout games", flush=True)

        rows = []
        for results in pool.map(
            _live_job, ((board, seat, estimator.weights) for board in HOLDOUT for seat in range(4))
        ):
            _write(out / "holdout" / f"{results[0]['board']}-{results[0]['seat']}.json", results)
            rows.extend(results)
            if len(rows) % 48 == 0:
                print(
                    f"Complete holdout games: {len(rows)}/{len(HOLDOUT) * 4 * len(ARMS)}",
                    flush=True,
                )
    assert sources == _source_binding()
    _write(out / "summary.json", summarize(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
