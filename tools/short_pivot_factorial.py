"""Cross learned second settlements and temporary strategy pivots on fresh boards."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path
from statistics import mean

from colonist_rl.joint_strategy import GuardedStrategy, first_placement
from colonist_rl.opening_position_value import setup_stage
from colonist_rl.race_action_effects import _key
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair
from tools.race_teacher_study import _interval
from tools.turn_win_study import _write

BOARDS = tuple(range(169197000, 169197012))
TABLES = ("heuristics", "mixed")
SCHEDULE = tuple((board, seat, table) for board in BOARDS for seat in range(4) for table in TABLES)
ARMS = {
    "raw_raw": ("raw", False, "raw", False),
    "recipe_raw": ("recipe", False, "raw", False),
    "recipe_knight": ("recipe", False, "knight_city", False),
    "learned_raw": ("recipe", True, "raw", False),
    "recipe_pivot": ("recipe", False, "raw", True),
    "learned_pivot": ("recipe", True, "raw", True),
}
CONTROLS = ("raw_raw", "recipe_raw", "recipe_knight")
ROUTED = tuple(arm for arm in ARMS if arm not in CONTROLS)
COMPARISONS = (
    ("recipe_raw", "raw_raw"),
    ("recipe_knight", "recipe_raw"),
    ("learned_raw", "recipe_raw"),
    ("recipe_pivot", "recipe_raw"),
    ("learned_pivot", "recipe_raw"),
    ("learned_pivot", "learned_raw"),
    ("learned_pivot", "recipe_pivot"),
    ("learned_pivot", "raw_raw"),
    ("learned_pivot", "recipe_knight"),
)
ROOT = Path(__file__).resolve().parents[1]


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source():
    paths = (
        "src/colonist_rl/planner/joint_strategy.py",
        "src/colonist_rl/planner/immediate_turn_win.py",
        "src/colonist_rl/planner/opening_portfolios.py",
        "src/colonist_rl/planner/opening_position_value.py",
        "src/colonist_rl/planner/public_turn_planner.py",
        "src/colonist_rl/opponents.py",
        "src/colonist_rl/race_action_effects.py",
        "src/colonist_rl/simulator.py",
        "src/colonist_rl/training.py",
        "tools/joint_strategy_match.py",
        "tools/joint_strategy_study.py",
        "tools/catan_wave_mixed_study.py",
        "tools/turn_win_study.py",
        "tools/short_pivot_factorial.py",
        "uv.lock",
    )
    return {name: _hash(ROOT / name) for name in paths}


def _model_paths(placement_path, pivot_path):
    return {
        "placement": placement_path,
        "pivot": pivot_path,
        "placement_source": ROOT / "src/colonist_rl/second_placement.py",
        "pivot_source": ROOT / "src/colonist_rl/short_pivot.py",
    }


def _load(placement_path, pivot_path):
    from colonist_rl.second_placement import SecondPlacementModel
    from colonist_rl.short_pivot import ShortPivotModel, ShortPivotPolicy

    return (
        SecondPlacementModel.load(placement_path),
        ShortPivotModel.load(pivot_path),
        ShortPivotPolicy,
    )


def _game(board, seat, table, arm, models):
    first_mode, learned, goal, pivot = ARMS[arm]
    driver = new_match(board, seat, table)

    def choose_setup(view, incumbent):
        if learned and setup_stage(view) == 2:
            return models[0].choose(view, incumbent)
        return first_placement(view, incumbent, first_mode)

    _, setup = play_setup(driver, choose_setup)
    settlements = [
        row for row in setup if row["actor"] == seat and row["prompt"] == "BUILD_INITIAL_SETTLEMENT"
    ]
    if len(settlements) != 2:
        raise ValueError("matched game did not expose both focal settlements")
    if any(
        row["incumbent"] is not None
        and row["action"] != row["incumbent"]
        and row not in settlements
        for row in setup
    ):
        raise ValueError("setup road action changed")
    changes = [row["action"] != row["incumbent"] for row in settlements]
    if (first_mode == "raw" and changes[0]) or (not learned and changes[1]):
        raise ValueError("placement changed outside its declared window")

    actor = models[2](goal, models[1]) if pivot else GuardedStrategy(goal)
    chance_seed = _key(board, 197, seat)
    result = finish_game(driver, actor, ChanceTape(chance_seed, driver))
    audit = actor.audit() if pivot else None
    return {
        "board": board,
        "seat": seat,
        "table": table,
        "arm": arm,
        "setup": setup,
        "chance_seed": chance_seed,
        "placement_changed": changes,
        "base_goal": goal,
        "pivot": audit,
        **result,
    }


def _triggers(row):
    return row["pivot"]["trigger_count"] if row["pivot"] is not None else 0


def _validate(rows):
    reference = rows[0]
    if any(
        (r["board"], r["seat"], r["table"], r["chance_seed"])
        != (reference["board"], reference["seat"], reference["table"], reference["chance_seed"])
        for r in rows
    ):
        raise ValueError("assignment changed board, seat, table, or chance")
    by_arm = {row["arm"]: row for row in rows}
    for a, b in combinations(rows, 2):
        same = a["setup"] == b["setup"] and a["base_goal"] == b["base_goal"]
        validate_pair(a, b, identity=same and not (_triggers(a) or _triggers(b)))
    for prefix in ("recipe", "learned"):
        static = by_arm.get(f"{prefix}_raw")
        pivot = by_arm.get(f"{prefix}_pivot")
        if static and pivot and static["setup"] != pivot["setup"]:
            raise ValueError("pivot changed a paired setup")


def _assignment(job):
    board, seat, table, arms, models = job
    model_objects = _load(*models) if models else None
    rows = [_game(board, seat, table, arm, model_objects) for arm in arms]
    _validate(rows)
    return rows


def contrast(keyed, boards, tables, candidate, control):
    blocks = [
        [
            int(keyed[board, seat, table, candidate]["won"])
            - int(keyed[board, seat, table, control]["won"])
            for table in tables
            for seat in range(4)
        ]
        for board in boards
    ]
    num_tables = len(tables)
    sums = [sum(block) for block in blocks]
    return {
        "wins_gained": sum(x > 0 for block in blocks for x in block),
        "wins_lost": sum(x < 0 for block in blocks for x in block),
        "win_rate_difference": sum(sums) / (4 * num_tables * len(boards)),
        "board_pair_sums": sums,
        "board_bootstrap_95": _interval([value / num_tables for value in sums]),
    }


def summarize(rows):
    keyed = {(r["board"], r["seat"], r["table"], r["arm"]): r for r in rows}
    expected = {(b, s, t, arm) for b, s, t in SCHEDULE for arm in ARMS}
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("need six arms for all 96 matched assignments")
    for board, seat, table in SCHEDULE:
        _validate([keyed[board, seat, table, arm] for arm in ARMS])
    for board in BOARDS:
        for seat in range(4):
            for a in ARMS:
                for b in ARMS:
                    validate_pair(
                        keyed[board, seat, TABLES[0], a], keyed[board, seat, TABLES[1], b]
                    )

    comparisons = {}
    for label, tables in (("pooled", TABLES), *((t, (t,)) for t in TABLES)):
        arms = {}
        for arm in ARMS:
            games = [keyed[b, s, t, arm] for b, s, t in SCHEDULE if t in tables]
            arms[arm] = {
                "games": len(games),
                "wins": sum(g["won"] for g in games),
                "mean_final_vp": mean(g["focal_vp"] for g in games),
                "changed_first": sum(g["placement_changed"][0] for g in games),
                "changed_second": sum(g["placement_changed"][1] for g in games),
                "games_with_pivot": sum(_triggers(g) > 0 for g in games),
                "pivots_started": sum(_triggers(g) for g in games),
                "pivots_restored": sum((g["pivot"] or {}).get("restored_count", 0) for g in games),
                "final_awards": dict(
                    Counter(
                        goal
                        for g in games
                        for goal in ("final_longest_road", "final_largest_army")
                        if g[goal]
                    )
                ),
            }
        effects = {f"{a}_minus_{b}": contrast(keyed, BOARDS, tables, a, b) for a, b in COMPARISONS}
        with_pivot = effects["learned_pivot_minus_recipe_pivot"]["board_pair_sums"]
        without_pivot = effects["learned_raw_minus_recipe_raw"]["board_pair_sums"]
        interaction = [a - b for a, b in zip(with_pivot, without_pivot, strict=True)]
        comparisons[label] = {
            "arms": arms,
            "effects": effects,
            "placement_pivot_interaction": {
                "win_rate_difference": sum(interaction) / (4 * len(tables) * len(BOARDS)),
                "board_pair_sums": interaction,
                "board_bootstrap_95": _interval([d / len(tables) for d in interaction]),
            },
        }
    return comparisons


def _run(out, phase, workers, model_args):
    source = _source()
    model_digests = None
    if phase == "controls":
        out.mkdir(parents=True, exist_ok=False)
        arms = CONTROLS
        _write(
            out / "protocol.json",
            {
                "schedule": SCHEDULE,
                "arms": ARMS,
                "source": source,
                "corrected_standard": True,
                "no_offers": True,
                "common_chance": "same keyed rolls and starting development deck per board and seat",
            },
        )
    else:
        if json.loads((out / "protocol.json").read_bytes())["source"] != source:
            raise ValueError("control source changed before frozen models were compared")
        paths = _model_paths(*model_args)
        model_digests = {name: _hash(path) for name, path in paths.items()}
        _write(out / "model-bindings.json", model_digests)
        arms = ROUTED
    target = out / phase
    target.mkdir(exist_ok=False)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs = ((board, seat, table, arms, model_args) for board, seat, table in SCHEDULE)
        for matches in pool.map(_assignment, jobs):
            m = matches[0]
            _write(target / f"{m['board']}-{m['seat']}-{m['table']}.json", matches)
            rows.extend(matches)
            if len(rows) % (16 * len(arms)) == 0:
                print(f"{phase} resolved {len(rows)}/{len(SCHEDULE) * len(arms)}", flush=True)
    if source != _source():
        raise ValueError("factorial source changed during play")
    if phase == "routed":
        if model_digests != {name: _hash(path) for name, path in paths.items()}:
            raise ValueError("frozen model or inference source changed during play")
        controls = [
            r
            for path in sorted((out / "controls").glob("*.json"))
            for r in json.loads(path.read_bytes())
        ]
        _write(out / "summary.json", summarize(controls + json.loads(json.dumps(rows))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=("controls", "routed"), required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--placement-model", type=Path)
    parser.add_argument("--pivot-model", type=Path)
    args = parser.parse_args()
    model_args = None
    if args.phase == "routed":
        if args.placement_model is None or args.pivot_model is None:
            parser.error("routed comparisons require both frozen model files")
        model_args = args.placement_model, args.pivot_model
    _run(args.out, args.phase, args.workers, model_args)


if __name__ == "__main__":
    main()
