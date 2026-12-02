"""Cross the frozen recipe opening and same-tile victim rule on fresh boards."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path
from statistics import mean

from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.race_action_effects import _key
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.joint_strategy_study import validate_pair
from tools.race_teacher_study import _interval
from tools.short_pivot_factorial import contrast
from tools.turn_win_study import _write

BOARDS = tuple(range(169198000, 169198024))
TABLES = ("heuristics", "mixed")
ARMS = {
    "raw": (False, False),
    "recipe": (True, False),
    "victim": (False, True),
    "stack": (True, True),
}
ROOT = Path(__file__).resolve().parents[1]


def bind_source():
    files = (
        "src/colonist_rl/planner/multi_plan_policy.py",
        "src/colonist_rl/planner/robber_victim.py",
        "src/colonist_rl/planner/opening_position_value.py",
        "src/colonist_rl/planner/opening_portfolios.py",
        "src/colonist_rl/planner/joint_strategy.py",
        "src/colonist_rl/planner/public_turn_planner.py",
        "src/colonist_rl/planner/immediate_turn_win.py",
        "src/colonist_rl/opponents.py",
        "src/colonist_rl/simulator.py",
        "src/colonist_rl/training.py",
        "src/colonist_rl/race_action_effects.py",
        "tools/joint_strategy_match.py",
        "tools/short_pivot_factorial.py",
        "tools/joint_strategy_study.py",
        "tools/race_teacher_study.py",
        "tools/opening_robber_stack_study.py",
        "uv.lock",
    )
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files}


def play(board, seat, table, arm, *, recipe, victim, goal="raw", factories=(), chance_domain=198):
    driver = new_match(board, seat, table)
    _, setup = play_setup(driver, recipe_placement if recipe else "raw")
    focal = [row for row in setup if row["actor"] == seat]
    if any(
        r["action"] != r["incumbent"] and (not recipe or r["prompt"] != "BUILD_INITIAL_SETTLEMENT")
        for r in focal
    ):
        raise ValueError("placement arm changed outside its two settlement choices")
    actor = MultiPlanPolicy(goal=goal, victim=victim, factories=factories)
    chance_seed = _key(board, chance_domain, seat)
    row = finish_game(driver, actor, ChanceTape(chance_seed, driver))
    return {
        "board": board,
        "seat": seat,
        "table": table,
        "arm": arm,
        "setup": setup,
        "chance_seed": chance_seed,
        "changed_settlements": tuple(
            r["action"] != r["incumbent"]
            for r in focal
            if r["prompt"] == "BUILD_INITIAL_SETTLEMENT"
        ),
        "victim_changes": actor.victim_changes,
        "evaluator_activations": actor.evaluator_activations,
        "base_goal": goal,
        **row,
    }


def _identity(a, b):
    validate_pair(a, b, identity=True)
    if any(a[k] != b[k] for k in ("rolls", "focal_vp", "focal_actions")):
        raise ValueError("unchanged paths did not reproduce full rolls and terminal indicators")


def _verify_assignment(rows):
    for a, b in combinations(rows, 2):
        if a["chance_seed"] != b["chance_seed"]:
            raise ValueError("board and seat have inconsistent chance streams")
        validate_pair(a, b)
    for table in TABLES:
        by_arm = {r["arm"]: r for r in rows if r["table"] == table}
        for off, on in (("raw", "victim"), ("recipe", "stack")):
            a, b = by_arm[off], by_arm[on]
            if a["setup"] != b["setup"]:
                raise ValueError("victim control changed the opening")
            if not b["victim_changes"]:
                _identity(a, b)
        for off, on in (("raw", "recipe"), ("victim", "stack")):
            if not any(by_arm[on]["changed_settlements"]):
                _identity(by_arm[off], by_arm[on])


def _assignment(job):
    board, seat = job
    rows = [
        play(board, seat, table, arm, recipe=recipe, victim=victim)
        for table in TABLES
        for arm, (recipe, victim) in ARMS.items()
    ]
    _verify_assignment(rows)
    return rows


def summarize(rows, boards=BOARDS):
    keyed = {(r["board"], r["seat"], r["table"], r["arm"]): r for r in rows}
    expected = {
        (b, seat, t, arm) for b in boards for seat in range(4) for t in TABLES for arm in ARMS
    }
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("need all four arms on each crossed assignment")
    for board in boards:
        for seat in range(4):
            _verify_assignment([keyed[board, seat, t, arm] for t in TABLES for arm in ARMS])
    report = {}
    for name, tables in (("pooled", TABLES), *((t, (t,)) for t in TABLES)):
        arms = {}
        for arm in ARMS:
            category = [r for r in rows if r["table"] in tables and r["arm"] == arm]
            arms[arm] = {
                "games": len(category),
                "wins": sum(r["won"] for r in category),
                "mean_vp": mean(r["focal_vp"] for r in category),
                "changed_first": sum(r["changed_settlements"][0] for r in category),
                "changed_second": sum(r["changed_settlements"][1] for r in category),
                "changed_victims": sum(len(r["victim_changes"]) for r in category),
                "games_with_changed_victim": sum(bool(r["victim_changes"]) for r in category),
            }
        effects = {
            f"{a}_minus_{b}": contrast(keyed, boards, tables, a, b)
            for a, b in (
                ("recipe", "raw"),
                ("victim", "raw"),
                ("stack", "raw"),
                ("stack", "recipe"),
                ("stack", "victim"),
            )
        }
        deltas = [
            a - b
            for a, b in zip(
                effects["stack_minus_recipe"]["board_pair_sums"],
                effects["victim_minus_raw"]["board_pair_sums"],
                strict=True,
            )
        ]
        report[name] = {
            "arms": arms,
            "effects": effects,
            "interaction": {
                "win_rate_difference": sum(deltas) / (4 * len(tables) * len(boards)),
                "board_pair_sums": deltas,
                "board_bootstrap_95": _interval([d / len(tables) for d in deltas]),
            },
        }
    report["selected_base"] = max(
        ARMS,
        key=lambda arm: (
            report["mixed"]["arms"][arm]["wins"],
            report["heuristics"]["arms"][arm]["wins"],
            -sum(ARMS[arm]),
        ),
    )
    return report


def run(out, workers):
    source = bind_source()
    out.mkdir(parents=True, exist_ok=False)
    (out / "cases").mkdir()
    _write(
        out / "protocol.json",
        {
            "boards": BOARDS,
            "seats": list(range(4)),
            "tables": TABLES,
            "arms": ARMS,
            "source": source,
            "workers": workers,
            "no_offers": True,
            "primary": "mixed table, victim-only vs raw and stack vs each other arm",
            "follow_on_base": "mixed wins, heuristic wins, fewer interventions, arm order",
        },
    )
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for games in pool.map(
            _assignment, ((board, seat) for board in BOARDS for seat in range(4))
        ):
            first = games[0]
            _write(out / "cases" / f"{first['board']}-{first['seat']}.json", games)
            rows.extend(games)
            if len(rows) % 64 == 0:
                print(f"Opening/robber games {len(rows)}/{len(BOARDS) * 4 * 8}", flush=True)
    if source != bind_source():
        raise ValueError("frozen source changed during play")
    _write(out / "summary.json", summarize(json.loads(json.dumps(rows))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=3)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
