"""Calibrate a snake forecast on development drafts and run a frozen paired pilot."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from time import perf_counter

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from colonist_rl.planner.seat_opening import SnakeForecast
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import (
    _configure_worker, _digest, _single_thread_environment, _source_digest, panel_protocol,
)
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair
from tools.race_teacher_study import _interval
from tools.turn_win_study import _write

PROTOCOL = Path(__file__).resolve().parents[1] / "docs/experiments/seat-aware-opening/protocol.json"
BUILDS = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


def draft(job):
    board, seat, table = job
    candidates = {}
    labels = {}

    def collect(view, incumbent):
        if setup_stage(view) == 1:
            forecast = SnakeForecast(view)
            if forecast.seat != seat:
                raise ValueError("unexpected public snake order")
            for option in opening_slate(view, incumbent):
                first = option.action.target
                eligible, uniform, weighted = forecast.survival(first)
                candidates[first] = (
                    np.flatnonzero(eligible), uniform[:, eligible].mean(axis=0),
                    weighted[:, eligible].mean(axis=0),
                )
        return recipe_placement(view, incumbent)

    _, initial = play_setup(new_match(board, seat, table), collect)
    recipe = next(r["action"]["target"] for r in initial if r["actor"] == seat)

    for first, (sites, uniform, weighted) in candidates.items():
        def replay(view, incumbent):
            stage = setup_stage(view)
            if stage == 1:
                return next(action for action in view.legal_actions if action.target == first)
            if stage == 2:
                legal = {action.target for action in view.legal_actions}
                if not legal <= set(sites):
                    raise ValueError("snake unexpectedly reopened a site")
                labels[first] = [int(site in legal) for site in sites]
            return recipe_placement(view, incumbent)

        play_setup(new_match(board, seat, table), replay)
    return [
        {"board": board, "seat": seat, "first": first, "recipe_first": first == recipe,
         "sites": sites.tolist(), "uniform": uniform.tolist(), "weighted": weighted.tolist(),
         "survived": labels[first]}
        for first, (sites, uniform, weighted) in candidates.items()
    ]


def arrays(rows):
    return tuple(np.concatenate([row[key] for row in rows]) for key in (
        "uniform", "weighted", "survived"
    ))


def fit(rows, seats):
    weights = {}
    for seat in seats:
        uniform, weighted, label = arrays([row for row in rows if row["seat"] == seat])
        delta = weighted - uniform
        denominator = delta @ delta
        weights[seat] = float(np.clip(delta @ (label - uniform) / denominator, 0, 1)) if denominator else 1.
    return weights


def calibration(rows, weights, *, recipe_choices_only=False):
    report = {}
    for seat, weight in weights.items():
        group = [row for row in rows if row["seat"] == seat and (
            row["recipe_first"] or not recipe_choices_only
        )]
        uniform, weighted, label = arrays(group)
        forecasts = {"forecast": uniform + weight * (weighted - uniform),
                     "uniform_legal": uniform, "recipe_available": np.ones_like(uniform)}
        report[seat] = {"drafts": len(group), "sites": len(label), "observed": label.mean()}
        for name, predicted in forecasts.items():
            bins = []
            for low, high in zip((0, .25, .5, .75), (.25, .5, .75, 1.01), strict=True):
                mask = (predicted >= low) & (predicted < high)
                if mask.any():
                    bins.append([low, int(mask.sum()), predicted[mask].mean(), label[mask].mean()])
            report[seat][name] = {
                "brier": ((predicted - label) ** 2).mean(),
                "predicted": predicted.mean(), "bins": bins,
            }
    return report


class TimedActor(MultiPlanPolicy):
    def __init__(self):
        super().__init__()
        self.latency = []

    def act(self, view):
        start = perf_counter()
        action = super().act(view)
        self.latency.append((perf_counter() - start) * 1000)
        return action


def play(job):
    board, seat, table, domain, weight = job
    rows = []
    for arm in ("recipe", "forecast"):
        driver = new_match(board, seat, table)
        detail = {}
        actual_menu = []

        def placement(view, incumbent):
            stage = setup_stage(view)
            if stage == 2:
                actual_menu.extend(action.target for action in view.legal_actions)
            if stage != 1:
                return recipe_placement(view, incumbent)
            start = perf_counter()
            slate = opening_slate(view, incumbent)
            recipe = max(slate, key=lambda option: option.recipe_score).action
            action = recipe
            if arm == "forecast":
                forecast = SnakeForecast(view)
                scores = [forecast.candidate(option, weight) for option in slate]
                target = max(scores, key=lambda row: row["score"])["site"]
                action = next(option.action for option in slate if option.action.target == target)
            detail.update(first=action.target, recipe_first=recipe.target,
                          first_ms=(perf_counter() - start) * 1000)
            if arm == "forecast" and action is not recipe:
                detail.update(scores=scores, observation=observation_to_dict(view))
            return action

        _, setup = play_setup(driver, placement)
        second = [r["action"]["target"] for r in setup
                  if r["actor"] == seat and r["prompt"] == "BUILD_INITIAL_SETTLEMENT"][1]
        first_build = {}

        def observe(view, action):
            if not first_build and action.kind in BUILDS:
                first_build.update(kind=action.kind, turn=view.context.turn_number)
                first_build["rolls"] = len(tape.rolls)

        seed = _key(board, domain, seat)
        tape = ChanceTape(seed, driver, reuse_observations=True)
        actor = TimedActor()
        terminal = finish_game(driver, actor, tape, on_focal=observe)
        rows.append({"board": board, "seat": seat, "arm": arm, "table": table,
                     "chance_seed": seed, "setup": setup, "actual_second_menu": actual_menu,
                     "second": second, "first_build": first_build, "latency_ms": actor.latency,
                     **detail, **terminal})
    validate_pair(*rows, identity=rows[0]["first"] == rows[1]["first"])
    return rows


def summarize(games, boards):
    summary = {}
    for index, arm in enumerate(("recipe", "forecast")):
        rows = [pair[index] for pair in games]
        builds = [row["first_build"]["rolls"] for row in rows if row["first_build"]]
        def latency(values):
            return dict(zip(("median", "p95"), np.percentile(values, (50, 95)).tolist(), strict=True))
        summary[arm] = {
            "games": len(rows), "wins": sum(row["won"] for row in rows),
            "first_build_count": len(builds), "first_build_mean_rolls": float(np.mean(builds)),
            "first_build_median_rolls": float(np.median(builds)),
            "first_build_by_kind": {kind: sum(row["first_build"].get("kind") == kind for row in rows)
                                    for kind in sorted(BUILDS)},
            "first_placement_ms": latency([row["first_ms"] for row in rows]),
            "continuation_ms": latency([ms for row in rows for ms in row["latency_ms"]]),
        }
    board_totals = [sum(int(b["won"]) - int(a["won"]) for a, b in games if a["board"] == board)
                    for board in boards]
    build_deltas = [b["first_build"]["rolls"] - a["first_build"]["rolls"]
                    for a, b in games if a["first_build"] and b["first_build"]]
    summary["paired"] = {
        "wins_gained": sum(b["won"] and not a["won"] for a, b in games),
        "wins_lost": sum(a["won"] and not b["won"] for a, b in games),
        "win_rate_difference": sum(board_totals) / len(games),
        "board_win_deltas": board_totals,
        "board_bootstrap_95": _interval(board_totals) if len(boards) >= 8 else None,
        "changed_by_seat": [sum(a["seat"] == seat and a["first"] != b["first"] for a, b in games)
                            for seat in range(4)],
        "paired_first_build_count": len(build_deltas),
        "paired_first_build_mean_roll_delta": float(np.mean(build_deltas)),
    }
    return summary


def run(out, workers, role):
    protocol = json.loads(PROTOCOL.read_text())
    seats, table, domain = (protocol[key] for key in ("seats", "table", "chance_domain"))
    boards = list(range(protocol[role][0], protocol[role][-1] + 1))
    metadata = panel_protocol(boards=boards, table=table, arms=["raw", "recipe"],
                              domain=domain, role="smoke" if role == "smoke" else "screen")
    manifest = {**protocol, "evaluated_boards": boards, "role": role, "workers": workers,
                "source_sha256": metadata["source_sha256"], "runtime": metadata["runtime"]}
    out.mkdir(parents=True, exist_ok=False)
    _write(out / "manifest.json", manifest)
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"),
                            initializer=_configure_worker) as pool,
    ):
        if role == "smoke":
            weights = dict.fromkeys(seats, 1.)
        else:
            dev = range(protocol["development"][0], protocol["development"][-1] + 1)
            development = [r for rs in pool.map(draft, ((b, s, table) for b in dev for s in seats))
                           for r in rs]
            weights = fit(development, seats)
            _write(out / "development.json", development)
            print(f"Frozen development weights {weights}", flush=True)
            _write(out / "weights.json", weights)
            holdout = [r for rs in pool.map(draft, ((b, s, table) for b in boards for s in seats))
                       for r in rs]
            _write(out / "holdout.json", holdout)
            _write(out / "calibration.json", {"all_slate": calibration(holdout, weights),
                   "recipe_first_only": calibration(holdout, weights, recipe_choices_only=True)})
            print("Held-out draft forecasts scored", flush=True)
        games = []
        (out / "cases").mkdir()
        for pair in pool.map(play, ((b, s, table, domain, weights[s]) for b in boards for s in seats)):
            games.append(pair)
            _write(out / "cases" / f"{pair[0]['board']}-{pair[0]['seat']}.json", pair)
            print(f"Resolved {len(games)}/{len(boards) * len(seats)} pairs", flush=True)
    if metadata["source_sha256"] != _source_digest() or protocol != json.loads(PROTOCOL.read_text()):
        raise ValueError("frozen source or protocol changed during play")
    _write(out / "summary.json", {**summarize(games, boards), "cases_sha256": _digest(games)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--role", choices=("smoke", "pilot"), required=True)
    args = parser.parse_args()
    run(args.out, args.workers, args.role)
