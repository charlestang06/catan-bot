"""Learn opening and first-pick preferences on matched terminal Catan games."""

from __future__ import annotations

import argparse
import hashlib
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.joint_opening_router import (
    FIRST_FEATURES,
    FIRST_RIDGE,
    SETUP_RIDGE,
    JointOpeningBundle,
    Preference,
    first_features,
    fit_preference,
    setup_features,
)
from colonist_rl.joint_strategy import STRATEGIES, GuardedStrategy, first_placement
from colonist_rl.opening_position_value import setup_stage
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.race_teacher_study import _sha, _source, _write

BOARDS = tuple(range(169190000, 169190020))
PROBE = (169190099,)
PLACEMENTS = ("raw", "recipe")
FIXED = tuple((p, goal) for p in PLACEMENTS for goal in STRATEGIES)
CHANCE_REPEATS = 3
POINT_WEIGHT = 0.005
ROOT = Path(__file__).resolve().parents[1]


def assignments(boards):
    for board in boards:
        index = board - BOARDS[0]
        table = "heuristics" if index % 2 == 0 else "mixed"
        for seat in (index % 4, (index + 1) % 4):
            yield board, seat, table


def _chance_seeds(board, seat):
    return tuple(board * 100 + seat * 10 + i for i in range(CHANCE_REPEATS))


def _setup_branch(board, seat, table, placement):
    driver = new_match(board, seat, table=table)
    first = None

    def select(view, incumbent):
        nonlocal first
        if setup_stage(view) != 1:
            return incumbent
        recipe = first_placement(view, incumbent, "recipe")
        first = {
            "version": view.context.version,
            "menu_size": len(view.legal_actions),
            "menu_sha256": _sha(observation_to_dict(view)),
            "incumbent": asdict(incumbent),
            "recipe": asdict(recipe),
            "features": first_features(view, incumbent, recipe),
        }
        return recipe if placement == "recipe" else incumbent

    opening, journal = play_setup(driver, select)
    if first is None:
        raise ValueError("a focal first settlement was not captured")
    prefix = journal[: first["version"]]
    own = [entry for entry in journal if entry["actor"] == seat]
    if len(own) != 4 or any(entry["action"] != entry["incumbent"] for entry in own[1:]):
        raise ValueError("setup changed another placement decision away from raw")
    if own[0]["action"] != first["recipe" if placement == "recipe" else "incumbent"]:
        raise ValueError("first placement deviated from its exact nominee")
    return (
        driver,
        first,
        prefix,
        {
            "view_sha256": _sha(observation_to_dict(opening)),
            "features": setup_features(opening),
            "journal": journal,
        },
    )


def _replay(driver, opening, seeds):
    games = {}
    for goal in STRATEGIES:
        runs = []
        for seed in seeds:
            replay = deepcopy(driver)
            if (
                _sha(observation_to_dict(replay.env.observe(driver.learner)))
                != opening["view_sha256"]
            ):
                raise ValueError("copied opening state changed")
            tape = ChanceTape(seed, replay)
            runs.append(finish_game(replay, GuardedStrategy(goal), tape))
        games[goal] = runs
    return {**opening, "games": games}


def _validate_chance(row):
    count = 0
    for i in range(CHANCE_REPEATS):
        matches = [row["openings"][placement]["games"][goal][i] for placement, goal in FIXED]
        longest = max((m["rolls"] for m in matches), key=len)
        for match in matches:
            rolls = match["rolls"]
            if not rolls or rolls != longest[: len(rolls)]:
                raise ValueError("matched strategies diverged from the common dice prefix")
            if (
                type(match["won"]) is not bool
                or match["won"] != (match["winner"] == row["seat"])
                or match["winner"] not in range(4)
            ):
                raise ValueError("mismatched winner label")
            count += len(rolls)
    return count


def _case(job):
    board, seat, table, out = job
    raw_driver, first, prefix, raw = _setup_branch(board, seat, table, "raw")
    seeds = _chance_seeds(board, seat)
    collapsed = first["incumbent"] == first["recipe"]
    recipe_branch = None
    if not collapsed:
        recipe_driver, recipe_first, recipe_prefix, recipe = _setup_branch(
            board, seat, table, "recipe"
        )
        if first != recipe_first or prefix != recipe_prefix:
            raise ValueError("raw and recipe branches do not share the full first menu")
        recipe_branch = (recipe_driver, recipe)
    raw = _replay(raw_driver, raw, seeds)
    recipe = raw if recipe_branch is None else _replay(*recipe_branch, seeds)
    row = {
        "board": board,
        "seat": seat,
        "table": table,
        "chance_seeds": seeds,
        "first_menu": first,
        "collapsed": collapsed,
        "openings": {"raw": raw, "recipe": recipe},
        "actual_games": CHANCE_REPEATS * len(STRATEGIES) * (2 - collapsed),
    }
    row["common_roll_checks"] = _validate_chance(row)
    _write(Path(out) / f"{board}-{seat}.json", row)
    return row


def _games(case, placement, goal):
    return case["openings"][placement]["games"][goal]


def _utility(games):
    return mean(g["won"] + POINT_WEIGHT * g["focal_vp"] for g in games)


def _setup_fit(cases):
    x, y, weights = [], [], []
    for case in cases:
        variants = ("raw",) if case["collapsed"] else PLACEMENTS
        for placement in variants:
            opening = case["openings"][placement]
            x.append(opening["features"])
            y.append(_utility(opening["games"]["knight_city"]) - _utility(opening["games"]["raw"]))
            weights.append(1 / len(variants))
    return fit_preference(x, y, strength=SETUP_RIDGE, weights=weights)


def _setup_goal(model, case, placement):
    value = model.value(case["openings"][placement]["features"])
    return STRATEGIES[int(value > 0)]


def _train_bundle(cases):
    """Fit placement on labels from independent in-training setup routers."""
    boards = sorted({case["board"] for case in cases})
    setup = _setup_fit(cases)
    routed_differences = []
    for board in boards:
        router = _setup_fit([case for case in cases if case["board"] != board])
        for case in cases:
            if case["board"] == board and not case["collapsed"]:
                raw, recipe = [
                    _utility(_games(case, p, _setup_goal(router, case, p))) for p in PLACEMENTS
                ]
                routed_differences.append((case["first_menu"]["features"], recipe - raw))
    if routed_differences:
        x, y = zip(*routed_differences, strict=True)
        first = fit_preference(x, y, strength=FIRST_RIDGE)
    else:
        first = Preference(0.0, (0.0,) * len(FIRST_FEATURES))
    return JointOpeningBundle(setup, first), routed_differences


def _fold(cases, held_out):
    training = [case for case in cases if case["board"] != held_out]
    if len({case["board"] for case in training}) < 2:
        raise ValueError("nested board cross-fit requires at least three total boards")
    bundle, labels = _train_bundle(training)
    best_fixed = max(
        FIXED,
        key=lambda pair: mean(_utility(_games(case, *pair)) for case in training),
    )
    return bundle, best_fixed, len(labels)


def _fold_choices(cases):
    rows = []
    for board in sorted({case["board"] for case in cases}):
        bundle, best_fixed, placement_train_n = _fold(cases, board)
        for case in cases:
            if case["board"] != board:
                continue
            proposed = (
                "raw" if case["collapsed"] else bundle.first_mode(case["first_menu"]["features"])
            )
            choices = {f"{p}_{goal}": (p, goal) for p, goal in FIXED} | {
                "fold_best_fixed": best_fixed,
                "routing_only": ("raw", _setup_goal(bundle.setup, case, "raw")),
                "recipe_routed": ("recipe", _setup_goal(bundle.setup, case, "recipe")),
                "joint": (proposed, _setup_goal(bundle.setup, case, proposed)),
            }
            for arm, (placement, goal) in choices.items():
                games = _games(case, placement, goal)
                rows.append(
                    {
                        "board": board,
                        "seat": case["seat"],
                        "table": case["table"],
                        "arm": arm,
                        "placement": placement,
                        "goal": goal,
                        "placement_train_n": placement_train_n,
                        "won": sum(g["won"] for g in games),
                        "mean_vp": mean(g["focal_vp"] for g in games),
                        "utility": _utility(games),
                    }
                )
    return rows


def _board_interval(values):
    rng = np.random.default_rng(169190000)
    sample = rng.choice(values, size=(10_000, len(values))).mean(axis=1)
    return np.quantile(sample, (0.025, 0.975)).tolist()


def _summarize(rows):
    arms = sorted({row["arm"] for row in rows})
    boards = sorted({row["board"] for row in rows})
    stats, by_board = {}, {}
    for arm in arms:
        batch = [row for row in rows if row["arm"] == arm]
        stats[arm] = {
            "wins": sum(row["won"] for row in batch),
            "played": CHANCE_REPEATS * len(batch),
            "mean_vp": mean(row["mean_vp"] for row in batch),
            "utility": mean(row["utility"] for row in batch),
            "placements": dict(Counter(row["placement"] for row in batch)),
            "strategies": dict(Counter(row["goal"] for row in batch)),
            "by_table": {
                table: {
                    "wins": sum(r["won"] for r in batch if r["table"] == table),
                    "played": CHANCE_REPEATS * sum(r["table"] == table for r in batch),
                    "strategies": dict(Counter(r["goal"] for r in batch if r["table"] == table)),
                }
                for table in ("heuristics", "mixed")
            },
        }
        by_board[arm] = [sum(row["won"] for row in batch if row["board"] == b) for b in boards]
    contrasts = {}
    for changing, control in (
        ("routing_only", "raw_raw"),
        ("routing_only", "raw_knight_city"),
        ("recipe_routed", "recipe_raw"),
        ("joint", "routing_only"),
        ("joint", "recipe_routed"),
        ("joint", "fold_best_fixed"),
    ):
        diffs = [a - b for a, b in zip(by_board[changing], by_board[control], strict=True)]
        contrasts[f"{changing}_minus_{control}"] = {
            "wins": sum(diffs),
            "win_rate": sum(diffs) / stats[changing]["played"],
            "board_deltas": diffs,
            "board_interval": _board_interval([d / (2 * CHANCE_REPEATS) for d in diffs]),
        }
    return {"arms": stats, "contrasts": contrasts}


def _validate_panel(boards, cases):
    keys = [(row["board"], row["seat"], row["table"]) for row in cases]
    if sorted(keys) != sorted(assignments(boards)) or len(set(keys)) != len(keys):
        raise ValueError("incomplete or invalid calibration board assignment")
    all_seeds = []
    for row in cases:
        expected = _chance_seeds(row["board"], row["seat"])
        if tuple(row["chance_seeds"]) != expected:
            raise ValueError("chance seeds moved across board/seat matches")
        all_seeds.extend(expected)
        for opening in row["openings"].values():
            if len(opening["journal"]) != 16 or any(
                len(opening["games"][goal]) != CHANCE_REPEATS for goal in STRATEGIES
            ):
                raise ValueError("game lost a completed setup checkpoint or chance replay")
        if row["collapsed"] and row["openings"]["raw"] != row["openings"]["recipe"]:
            raise ValueError("equivalent first picks must reuse the same outcomes")
        if _validate_chance(row) != row["common_roll_checks"]:
            raise ValueError("stored roll-prefix coverage changed")
    if len(all_seeds) != len(set(all_seeds)):
        raise ValueError("chance streams were reused across distinct board/seat cases")


def _sources():
    paths = (Path(__file__), ROOT / "tools/joint_strategy_match.py")
    return {
        "project": _source(),
        "runner_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in paths
        },
    }


def run(out, workers, *, probe=False):
    out.mkdir(parents=True, exist_ok=False)
    boards = PROBE if probe else BOARDS
    sources = _sources()
    started = time.monotonic()
    _write(
        out / "intent.json",
        {
            "boards": boards,
            "assignments": tuple(assignments(boards)),
            "chance_repeats": CHANCE_REPEATS,
            "point_weight": POINT_WEIGHT,
            "setup_ridge": SETUP_RIDGE,
            "first_ridge": FIRST_RIDGE,
            "seat_level_setup_weights": True,
            "corrected": True,
            "no_domestic_offers": True,
            "sources": sources,
        },
    )
    packets = out / "cases"
    packets.mkdir()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        cases = []
        jobs = ((*job, str(packets)) for job in assignments(boards))
        for row in pool.map(_case, jobs):
            cases.append(row)
            print(
                f"{row['board']}/{row['seat']} {row['table']} completed "
                f"{row['actual_games']} games",
                flush=True,
            )
    _validate_panel(boards, cases)
    if sources != _sources():
        raise ValueError("source binding changed during the experiment")
    coverage = {
        "distinct_first_menu_choices": sum(not row["collapsed"] for row in cases),
        "cases": len(cases),
        "actual_games": sum(row["actual_games"] for row in cases),
        "eligible_games_before_reuse": len(cases) * len(FIXED) * CHANCE_REPEATS,
        "roll_prefix_checks": sum(row["common_roll_checks"] for row in cases),
        "elapsed_seconds": time.monotonic() - started,
    }
    if probe:
        _write(out / "result.json", coverage)
        return
    bundle, labels = _train_bundle(cases)
    _write(
        out / "frozen.json",
        {
            **bundle.to_dict(),
            "boards": boards,
            "point_weight": POINT_WEIGHT,
            "setup_ridge": SETUP_RIDGE,
            "first_ridge": FIRST_RIDGE,
            "placement_training_cases": len(labels),
        },
    )
    if bundle != JointOpeningBundle.load(out / "frozen.json"):
        raise ValueError("serializing the bundle changed its predictions")
    choices = _fold_choices(cases)
    _write(out / "crossfit.json", choices)
    _write(out / "result.json", {**coverage, **_summarize(choices)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, probe=args.probe)


if __name__ == "__main__":
    main()
