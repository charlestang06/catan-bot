"""Train and evaluate a second-settlement model after real recipe-first play."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import monotonic

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.joint_strategy import GuardedStrategy, first_placement
from colonist_rl.opening_position_value import opening_slate, setup_stage
from colonist_rl.second_placement import (
    CHANGED_FIRST_WEIGHT,
    RIDGE,
    SecondPlacementModel,
    candidate_features,
    fit_second_placement,
)
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.race_teacher_study import _sha, _source, _write

TRAIN = tuple(range(169194000, 169194020))
HOLDOUT = tuple(range(169194100, 169194112))
PROBE = (169194099,)
PHASES = {"calibration": TRAIN, "holdout": HOLDOUT, "probe": PROBE}
ARMS = ("raw", "recipe", "learned")
STREAMS = 2
VP_WEIGHT = 0.005


def assignments(phase):
    for board in PHASES[phase]:
        index = board - TRAIN[0]
        table = "heuristics" if index % 2 == 0 else "mixed"
        seats = range(4) if phase == "holdout" else (index % 4, (index + 1) % 4)
        for seat in seats:
            yield board, seat, table


def _chance(board, seat):
    return tuple(board * 100 + seat * 10 + i for i in range(STREAMS))


def _setup(board, seat, table, second=None):
    """Replay the deterministic prefix and optionally force one original second action."""
    driver = new_match(board, seat, table=table)
    menu, incumbent, first = None, None, None

    def choose(view, raw):
        nonlocal menu, incumbent, first
        stage = setup_stage(view)
        if stage == 1:
            action = first_placement(view, raw, "recipe")
            first = {
                "version": view.context.version,
                "incumbent": asdict(raw),
                "action": asdict(action),
                "changed": action is not raw,
            }
            return action
        if stage == 2:
            menu, incumbent = view, raw
            if second is not None:
                return next(a for a in view.legal_actions if a == second)
        return raw

    opening, journal = play_setup(driver, choose)
    if menu is None or first is None:
        raise ValueError("did not reach the real second-settlement menu")
    own = [row for row in journal if row["actor"] == seat]
    if len(own) != 4 or any(own[i]["action"] != own[i]["incumbent"] for i in (1, 3)):
        raise ValueError("a setup road departed from the raw planner")
    expected_second = incumbent if second is None else second
    if own[0]["action"] != first["action"] or own[2]["action"] != asdict(expected_second):
        raise ValueError("the setup journal does not match the chosen settlements")
    return driver, opening, journal, first, menu, incumbent


def _replay(driver, checkpoint, seeds):
    matches = []
    for seed in seeds:
        copy = deepcopy(driver)
        if _sha(observation_to_dict(copy.env.observe(copy.learner))) != checkpoint:
            raise ValueError("copied completed opening has a different public state")
        tape = ChanceTape(seed, copy)
        matches.append(finish_game(copy, GuardedStrategy("raw"), tape))
    return matches


def _verify_streams(case):
    played = [r for r in case["slate"] if "games" in r]
    coverage = 0
    for stream in range(STREAMS):
        matches = [row["games"][stream] for row in played]
        longest = max((r["rolls"] for r in matches), key=len)
        for game in matches:
            rolls = game["rolls"]
            if not rolls or rolls != longest[: len(rolls)]:
                raise ValueError("common dice streams diverged by turn")
            if (
                type(game["won"]) is not bool
                or game["winner"] not in range(4)
                or game["won"] != (game["winner"] == case["seat"])
            ):
                raise ValueError("invalid terminal win label")
            coverage += len(rolls)
    return coverage


def _case(job):
    board, seat, table, out, model = job
    base = _setup(board, seat, table)
    _, _, journal, first, menu, incumbent = base
    root = observation_to_dict(menu)
    root_hash = _sha(root)
    prefix = journal[: menu.context.version]
    seeds = _chance(board, seat)
    slate = opening_slate(menu, incumbent)
    if len(slate) != 4 or len({c.action for c in slate}) != 4:
        raise ValueError("standard second setup must have four distinct exact nominees")
    choices = {
        "raw": 0,
        "recipe": max(range(len(slate)), key=lambda i: slate[i].recipe_score),
    }
    if model is not None:
        pick = model.choose(menu, incumbent)
        choices["learned"] = next(i for i, c in enumerate(slate) if c.action is pick)
    selected = set(choices.values()) if model is not None else set(range(len(slate)))

    rows = []
    for i, candidate in enumerate(slate):
        row = {**asdict(candidate), "model_features": candidate_features(candidate)}
        if i in selected:
            branch = base if i == 0 else _setup(board, seat, table, candidate.action)
            driver, opening, sequence, branch_first, branch_menu, branch_incumbent = branch
            if (
                branch_first != first
                or sequence[: menu.context.version] != prefix
                or _sha(observation_to_dict(branch_menu)) != root_hash
                or branch_incumbent != incumbent
            ):
                raise ValueError("a nominee was compared at a different first-pick or second menu")
            checkpoint = _sha(observation_to_dict(opening))
            row.update(
                {
                    "setup": sequence,
                    "completed_setup_sha256": checkpoint,
                    "games": _replay(driver, checkpoint, seeds),
                }
            )
        rows.append(row)
    result = {
        "board": board,
        "seat": seat,
        "table": table,
        "first_pick": first,
        "second_root_sha256": root_hash,
        "second_root": root,
        "chance_seeds": seeds,
        "arms": choices,
        "slate": rows,
        "actual_games": len(selected) * STREAMS,
    }
    result["roll_checks"] = _verify_streams(result)
    _write(Path(out) / f"{board}-{seat}.json", result)
    return result


def _utility(games):
    return mean(g["won"] + VP_WEIGHT * g["focal_vp"] for g in games)


def _fit(cases):
    return fit_second_placement(
        (
            case["first_pick"]["changed"],
            [row["model_features"] for row in case["slate"]],
            [_utility(row["games"]) for row in case["slate"]],
        )
        for case in cases
    )


def _cross_fit_model(cases, board):
    return _fit(case for case in cases if case["board"] != board)


def _pick_rows(cases, *, crossfit):
    rows = []
    fitted = (
        {board: _cross_fit_model(cases, board) for board in {c["board"] for c in cases}}
        if crossfit
        else {}
    )
    for case in cases:
        choice = dict(case["arms"])
        slate = case["slate"]
        if crossfit:
            choice["learned"] = fitted[case["board"]].best_index(
                row["model_features"] for row in slate
            )
        raw, recipe = choice["raw"], choice["recipe"]
        for arm, index in choice.items():
            nominee = slate[index]
            rows.append(
                {
                    "board": case["board"],
                    "seat": case["seat"],
                    "table": case["table"],
                    "changed_first": case["first_pick"]["changed"],
                    "arm": arm,
                    "nominee": index,
                    "site": nominee["action"]["target"],
                    "raw": index == raw,
                    "recipe": index == recipe,
                    "wins": sum(g["won"] for g in nominee["games"]),
                    "mean_vp": mean(g["focal_vp"] for g in nominee["games"]),
                    "utility": _utility(nominee["games"]),
                }
            )
    return rows


def _board_bootstrap(values):
    rng = np.random.default_rng(169194000)
    draws = rng.choice(values, (10000, len(values))).mean(axis=1)
    return np.quantile(draws, (0.025, 0.975)).tolist()


def _summary(rows):
    boards, arms = sorted({row["board"] for row in rows}), {}

    def totals(games):
        return {
            "cases": len(games),
            "games": len(games) * STREAMS,
            "wins": sum(r["wins"] for r in games),
            "mean_vp": mean(r["mean_vp"] for r in games) if games else None,
            "second_changes_from_raw": sum(not r["raw"] for r in games),
            "second_changes_from_recipe": sum(not r["recipe"] for r in games),
        }

    for arm in ARMS:
        batch = [r for r in rows if r["arm"] == arm]
        arms[arm] = {
            **totals(batch),
            "changed_first": totals([r for r in batch if r["changed_first"]]),
            "unchanged_first": totals([r for r in batch if not r["changed_first"]]),
            "heuristics": totals([r for r in batch if r["table"] == "heuristics"]),
            "mixed": totals([r for r in batch if r["table"] == "mixed"]),
            "nominee_counts": dict(Counter(r["nominee"] for r in batch)),
            "outside_raw_and_recipe": sum(not r["raw"] and not r["recipe"] for r in batch),
        }
    keyed = {(r["arm"], r["board"], r["seat"]): r for r in rows}
    if len(keyed) != len(rows):
        raise ValueError("duplicate matched arm")
    contrasts = {}
    for treatment, control in (("learned", "raw"), ("learned", "recipe"), ("recipe", "raw")):
        win_delta, vp_delta = [], []
        for board in boards:
            seats = [r["seat"] for r in rows if r["board"] == board and r["arm"] == "raw"]
            for field, values in (("wins", win_delta), ("mean_vp", vp_delta)):
                values.append(
                    mean(
                        keyed[treatment, board, seat][field] - keyed[control, board, seat][field]
                        for seat in seats
                    )
                )
        rate_delta = [v / STREAMS for v in win_delta]
        contrasts[f"{treatment}_minus_{control}"] = {
            "win_rate_difference": mean(rate_delta),
            "win_board_interval": _board_bootstrap(rate_delta),
            "mean_vp_difference": mean(vp_delta),
            "vp_board_interval": _board_bootstrap(vp_delta),
            "board_win_rate_differences": rate_delta,
        }
    return {"arms": arms, "contrasts": contrasts}


def _validate_panel(phase, cases):
    observed = [(r["board"], r["seat"], r["table"]) for r in cases]
    if len(set(observed)) != len(cases) or sorted(observed) != sorted(assignments(phase)):
        raise ValueError("incomplete or overlapping board/seat schedule")
    seeds = []
    for r in cases:
        seeds.extend(r["chance_seeds"])
        if tuple(r["chance_seeds"]) != _chance(r["board"], r["seat"]):
            raise ValueError("unexpected common chance seeds")
        if _verify_streams(r) != r["roll_checks"]:
            raise ValueError("matched draw audit did not reproduce")
    if len(seeds) != len(set(seeds)):
        raise ValueError("duplicate chance seeds across boards and seats")


def _sources():
    here = Path(__file__)
    return {
        "project": _source(),
        "tools_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (here, here.with_name("joint_strategy_match.py"))
        },
    }


def run(out, phase, workers, model_path=None):
    if sum(map(len, PHASES.values())) != len(set().union(*PHASES.values())):
        raise ValueError("calibration, holdout and probe boards must be disjoint")
    model = None
    sources = _sources()
    model_sha = None
    if phase == "holdout":
        if model_path is None:
            raise ValueError("holdout requires a frozen calibration model")
        frozen = model_path.read_bytes()
        if json.loads(frozen).get("boards") != list(TRAIN):
            raise ValueError("holdout model was not frozen on the declared calibration boards")
        model = SecondPlacementModel.load(model_path)
        model_sha = hashlib.sha256(frozen).hexdigest()
    out.mkdir(parents=True, exist_ok=False)
    packets = out / "cases"
    packets.mkdir()
    if model is not None:
        (out / "opening-model.json").write_bytes(frozen)
    started = monotonic()
    _write(
        out / "intent.json",
        {
            "phase": phase,
            "assignments": list(assignments(phase)),
            "focal_continuation": "guarded raw",
            "first_placement": "recipe",
            "streams": STREAMS,
            "changed_first_weight": CHANGED_FIRST_WEIGHT,
            "ridge": RIDGE,
            "vp_weight": VP_WEIGHT,
            "corrected": True,
            "no_domestic_offers": True,
            "frozen_model_sha256": model_sha,
            "sources": sources,
        },
    )
    cases = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = ((*job, str(packets), model) for job in assignments(phase))
        for result in pool.map(_case, jobs):
            cases.append(result)
            print(
                f"{phase} {result['board']}/{result['seat']} resolved {result['actual_games']} games",
                flush=True,
            )
    _validate_panel(phase, cases)
    if sources != _sources():
        raise ValueError("source binding changed during evaluation")
    stats = {
        "cases": len(cases),
        "changed_first": sum(r["first_pick"]["changed"] for r in cases),
        "actual_games": sum(r["actual_games"] for r in cases),
        "roll_checks": sum(r["roll_checks"] for r in cases),
        "elapsed_seconds": monotonic() - started,
    }
    if phase == "calibration":
        model = _fit(cases)
        _write(
            out / "frozen.json",
            {
                **model.to_dict(),
                "boards": TRAIN,
                "vp_weight": VP_WEIGHT,
                "changed_first_weight": CHANGED_FIRST_WEIGHT,
                "ridge": RIDGE,
            },
        )
        if model != SecondPlacementModel.load(out / "frozen.json"):
            raise ValueError("frozen model serialization failed")
    if phase != "probe":
        rows = _pick_rows(cases, crossfit=phase == "calibration")
        _write(out / "scored.json", rows)
        stats.update(_summary(rows))
    _write(out / "result.json", stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=PHASES, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.phase, args.workers, args.model)


if __name__ == "__main__":
    main()
