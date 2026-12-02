"""Fresh paired comparison of settlement choice, opening routing, and midgame pivots."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from time import perf_counter

from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.race_action_effects import _key
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.race_teacher_study import _interval
from tools.turn_win_study import _write

BOARDS = tuple(range(169193000, 169193016))
SCHEDULE = tuple(
    (board, seat, "heuristics" if board % 2 == 0 else "mixed")
    for board in BOARDS
    for seat in range(4)
)
ARMS = {
    "raw_raw": ("raw", "raw"),
    "recipe_raw": ("recipe", "raw"),
    "raw_knight": ("raw", "knight_city"),
    "raw_opening": ("raw", "opening"),
    "recipe_opening": ("recipe", "opening"),
    "joint_opening": ("joint", "opening"),
    "raw_pivot": ("raw", "pivot"),
    "recipe_pivot": ("recipe", "pivot"),
    "joint_pivot": ("joint", "pivot"),
}
CONTROLS = ("raw_raw", "recipe_raw", "raw_knight")
ROUTED = tuple(name for name in ARMS if name not in CONTROLS)
CONTRASTS = (
    ("recipe_raw", "raw_raw"),
    ("raw_knight", "raw_raw"),
    ("raw_opening", "raw_raw"),
    ("raw_opening", "raw_knight"),
    ("recipe_opening", "raw_opening"),
    ("joint_opening", "recipe_opening"),
    ("joint_opening", "raw_opening"),
    ("raw_pivot", "raw_opening"),
    ("recipe_pivot", "recipe_opening"),
    ("joint_pivot", "joint_opening"),
    ("recipe_pivot", "raw_pivot"),
    ("joint_pivot", "recipe_pivot"),
    ("joint_pivot", "raw_raw"),
    ("recipe_pivot", "raw_raw"),
)


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_binding():
    root = Path(__file__).resolve().parents[1]
    paths = (
        "src/colonist_rl/planner/joint_strategy.py",
        "src/colonist_rl/planner/immediate_turn_win.py",
        "src/colonist_rl/planner/opening_portfolios.py",
        "src/colonist_rl/planner/opening_position_value.py",
        "src/colonist_rl/planner/public_turn_planner.py",
        "src/colonist_rl/race_action_effects.py",
        "src/colonist_rl/opponents.py",
        "src/colonist_rl/simulator.py",
        "src/colonist_rl/training.py",
        "tools/joint_strategy_match.py",
        "tools/joint_strategy_study.py",
        "tools/catan_wave_mixed_study.py",
        "tools/turn_win_study.py",
        "uv.lock",
    )
    return {path: _digest(root / path) for path in paths}


def _load_models(opening_path, pivot_path):
    from colonist_rl.joint_opening_router import JointOpeningBundle
    from colonist_rl.midgame_router import MidgameModel, MidgameRouter

    return (
        JointOpeningBundle.load(opening_path),
        MidgameModel.load(pivot_path),
        MidgameRouter,
    )


def _game(board, seat, table, name, models):
    placement, continuation = ARMS[name]
    driver = new_match(board, seat, table)
    opening = models[0] if models else None
    setup, journal = play_setup(driver, opening.choose_first if placement == "joint" else placement)
    changes = [r for r in journal if r["incumbent"] is not None and r["incumbent"] != r["action"]]
    first = next(
        r for r in journal if r["actor"] == seat and r["prompt"] == "BUILD_INITIAL_SETTLEMENT"
    )
    if changes and (changes != [first] or placement == "raw"):
        raise ValueError("a placement arm changed outside the declared first settlement")

    goal = opening.choose_setup(setup) if continuation in ("opening", "pivot") else continuation
    if continuation == "pivot":
        if models is None:
            raise ValueError("pivot arm needs frozen models")
        _, pivot, router = models
        actor = router(goal, pivot)
    else:
        actor = GuardedStrategy(goal)
    chance_seed = _key(board, 100, seat)
    tape = ChanceTape(chance_seed, driver)
    started = perf_counter()
    result = finish_game(driver, actor, tape)
    audit = actor.audit() if continuation == "pivot" else None
    return {
        "board": board,
        "seat": seat,
        "arm": name,
        "table": table,
        "chance_seed": chance_seed,
        "setup": journal,
        "changed_first_settlement": bool(changes),
        "first_settlement": first["action"]["target"],
        "initial_goal": goal,
        "pivot": audit,
        "wall_ms": (perf_counter() - started) * 1000,
        **result,
    }


def validate_pair(left, right, *, identity=False):
    if any(tuple(a) != tuple(b) for a, b in zip(left["rolls"], right["rolls"])):
        raise ValueError("paired roll values do not agree")
    if identity and any(left[k] != right[k] for k in ("setup", "trace_sha256", "winner", "steps")):
        raise ValueError("same setup and continuation failed identity across arms")


def _validate_assignment(rows):
    exemplar = rows[0]
    if any(
        (r["board"], r["seat"], r["table"], r["chance_seed"])
        != (exemplar["board"], exemplar["seat"], exemplar["table"], exemplar["chance_seed"])
        for r in rows
    ):
        raise ValueError("inconsistent matched assignment")
    keyed = {r["arm"]: r for r in rows}
    for row in rows[1:]:
        validate_pair(exemplar, row)
    for placement in ("raw", "recipe", "joint"):
        static = keyed.get(f"{placement}_opening")
        adaptive = keyed.get(f"{placement}_pivot")
        if static and adaptive:
            if (
                static["setup"] != adaptive["setup"]
                or static["initial_goal"] != adaptive["initial_goal"]
            ):
                raise ValueError("pivot and opening-only compare different initial policies")
            validate_pair(static, adaptive, identity=adaptive["pivot"]["switch_count"] == 0)
    for row in rows:
        for other in rows:
            if (
                row is not other
                and row["setup"] == other["setup"]
                and row["initial_goal"] == other["initial_goal"]
                and all(r["pivot"] is None or r["pivot"]["switch_count"] == 0 for r in (row, other))
            ):
                validate_pair(row, other, identity=True)


def _play_assignment(job):
    board, seat, table, names, model_paths = job
    models = _load_models(*model_paths) if model_paths else None
    rows = [_game(board, seat, table, name, models) for name in names]
    _validate_assignment(rows)
    return rows


def contrast(keyed, boards, treatment, control):
    pairs = [
        [
            int(keyed[board, seat, treatment]["won"]) - int(keyed[board, seat, control]["won"])
            for seat in range(4)
        ]
        for board in boards
    ]
    deltas = [sum(block) for block in pairs]
    return {
        "wins_gained": sum(d == 1 for block in pairs for d in block),
        "wins_lost": sum(d == -1 for block in pairs for d in block),
        "win_rate_difference": sum(deltas) / (4 * len(pairs)),
        "board_deltas": deltas,
        "board_bootstrap_95": _interval(deltas),
    }


def _table_summary(keyed, boards):
    arms = {}
    for name in ARMS:
        games = [keyed[board, seat, name] for board in boards for seat in range(4)]
        pivots = [g["pivot"] for g in games if g["pivot"] is not None]
        checks = Counter(c["reason"] for p in pivots for c in p["checks"])
        switches = [p["switch_count"] for p in pivots]
        arms[name] = {
            "games": len(games),
            "wins": sum(g["won"] for g in games),
            "mean_final_vp": mean(g["focal_vp"] for g in games),
            "first_placement_changes": sum(g["changed_first_settlement"] for g in games),
            "initial_goal": dict(Counter(g["initial_goal"] for g in games)),
            "pivot_games": sum(count > 0 for count in switches),
            "switches": sum(switches),
            "pivot_checks": dict(checks),
            "final_largest_army": sum(g["final_largest_army"] for g in games),
            "final_longest_road": sum(g["final_longest_road"] for g in games),
        }
    comparisons = {f"{a}_minus_{b}": contrast(keyed, boards, a, b) for a, b in CONTRASTS}
    interactions = {}
    baseline = comparisons["recipe_raw_minus_raw_raw"]["board_deltas"]
    for rule in ("opening", "pivot"):
        values = comparisons[f"recipe_{rule}_minus_raw_{rule}"]["board_deltas"]
        deltas = [a - b for a, b in zip(values, baseline, strict=True)]
        interactions[rule] = {
            "win_rate_difference": sum(deltas) / (4 * len(boards)),
            "board_deltas": deltas,
            "board_bootstrap_95": _interval(deltas),
        }
    return {
        "arms": arms,
        "comparisons": comparisons,
        "placement_strategy_interaction": interactions,
    }


def summarize(rows):
    expected = {(b, seat, arm) for b, seat, _ in SCHEDULE for arm in ARMS}
    keyed = {(r["board"], r["seat"], r["arm"]): r for r in rows}
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("need the full nine-arm matched factorial panel")
    for board, seat, table in SCHEDULE:
        pair = [keyed[board, seat, arm] for arm in ARMS]
        if any(r["table"] != table for r in pair):
            raise ValueError("unexpected opponent table")
        _validate_assignment(pair)
    results = {"combined": _table_summary(keyed, BOARDS)}
    for table in ("heuristics", "mixed"):
        boards = tuple(b for b, seat, name in SCHEDULE if not seat and name == table)
        results[table] = _table_summary(keyed, boards)
    return results


def _run(out, phase, workers, model_paths):
    source = _source_binding()
    if phase == "controls":
        out.mkdir(parents=True, exist_ok=False)
        names = CONTROLS
        _write(
            out / "protocol.json",
            {
                "schedule": SCHEDULE,
                "arms": ARMS,
                "sources": source,
                "corrected_standard": True,
                "domestic_offers": False,
                "chance": "common dice by turn, steals by ordinal, remaining development deck shuffle",
            },
        )
    else:
        protocol = json.loads((out / "protocol.json").read_bytes())
        if protocol["sources"] != source:
            raise ValueError("control source binding changed before routed comparison")
        if not model_paths:
            raise ValueError("need both frozen model files for routed arms")
        names = ROUTED
        paths = {
            "opening_model": Path(model_paths[0]),
            "pivot_model": Path(model_paths[1]),
            "opening_router": Path("src/colonist_rl/joint_opening_router.py"),
            "midgame_router": Path("src/colonist_rl/midgame_router.py"),
        }
        _write(out / "model-bindings.json", {k: _digest(path) for k, path in paths.items()})
    path = out / phase
    path.mkdir(exist_ok=False)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for games in pool.map(
            _play_assignment,
            ((board, seat, table, names, model_paths) for board, seat, table in SCHEDULE),
        ):
            first = games[0]
            _write(path / f"{first['board']}-{first['seat']}.json", games)
            rows.extend(games)
            if len(rows) % (16 * len(names)) == 0:
                print(f"{phase} resolved {len(rows)}/{len(SCHEDULE) * len(names)}", flush=True)
    if source != _source_binding():
        raise ValueError("study source changed during a panel")
    if phase == "routed":
        controls = [
            row
            for p in sorted((out / "controls").glob("*.json"))
            for row in json.loads(p.read_bytes())
        ]
        _write(out / "summary.json", summarize(controls + json.loads(json.dumps(rows))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=("controls", "routed"), required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--opening-model", type=Path)
    parser.add_argument("--pivot-model", type=Path)
    args = parser.parse_args()
    if args.phase == "routed" and (args.opening_model is None or args.pivot_model is None):
        parser.error("routed needs --opening-model and --pivot-model")
    paths = (str(args.opening_model), str(args.pivot_model)) if args.phase == "routed" else ()
    _run(args.out, args.phase, args.workers, paths)


if __name__ == "__main__":
    main()
