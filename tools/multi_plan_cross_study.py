"""Cross destination and held-road scoring inside the same public turn search."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path
from statistics import mean

from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.race_action_effects import _key
from tools.joint_strategy_match import ChanceTape, new_match, play_setup
from tools.joint_strategy_study import validate_pair
from tools.opening_robber_stack_study import ARMS as STACK_ARMS
from tools.opening_robber_stack_study import ROOT, TABLES, bind_source
from tools.race_teacher_study import _interval
from tools.shared_prefix_match import finish_matched
from tools.short_pivot_factorial import contrast
from tools.turn_win_study import _write

BOARDS = tuple(range(169202000, 169202012))
ARMS = ("raw", "knight_city", "base", "roads", "defense", "both")
COMPARISONS = (
    ("base", "raw"),
    ("roads", "base"),
    ("defense", "base"),
    ("both", "base"),
    ("both", "roads"),
    ("both", "defense"),
    ("both", "raw"),
    ("both", "knight_city"),
)


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sources():
    names = (
        "src/colonist_rl/planner/destination_roads.py",
        "src/colonist_rl/planner/road_award_defense.py",
        "src/colonist_rl/planner/road_continuation.py",
        "tools/multi_plan_cross_study.py",
        "tools/shared_prefix_match.py",
    )
    return {**bind_source(), **{name: _hash(ROOT / name) for name in names}}


class _AtView:
    """Reuse a pure decision or root-bound evaluator on one immutable view."""

    def __init__(self, fn):
        self.fn = fn
        self.view = self.result = None

    def __call__(self, view):
        if view is not self.view:
            self.view = view
            self.result = self.fn(view)
        return self.result

    def act(self, view):
        return self(view)


def _group(
    board,
    seat,
    table,
    recipe,
    roster,
    *,
    chance_domain=202,
    reuse_observations=False,
    on_split=None,
    on_setup_focal=None,
):
    driver = new_match(board, seat, table)
    _, setup = play_setup(driver, recipe_placement if recipe else "raw", on_focal=on_setup_focal)
    tape = ChanceTape(
        _key(board, chance_domain, seat), driver, reuse_observations=reuse_observations
    )
    parents = {goal: _AtView(GuardedStrategy(goal).act) for goal in ("raw", "knight_city")}
    cached = {}
    actors = {}
    for name, (goal, victim, factories) in roster.items():
        for factory in factories:
            if factory not in cached:
                cached[factory] = _AtView(factory)
        policy = MultiPlanPolicy(
            goal=goal, victim=victim, factories=tuple(cached[f] for f in factories)
        )
        policy.parent = parents[goal]
        actors[name] = policy
    matches, steps = finish_matched(driver, tape, actors, on_split=on_split)
    focal = [row for row in setup if row["actor"] == seat]
    rows = [
        {
            "board": board,
            "seat": seat,
            "table": table,
            "arm": name,
            "setup": setup,
            "chance_seed": tape.seed,
            "changed_settlements": tuple(
                row["action"] != row["incumbent"]
                for row in focal
                if row["prompt"] == "BUILD_INITIAL_SETTLEMENT"
            ),
            "victim_changes": actors[name].victim_changes,
            "evaluator_activations": actors[name].evaluator_activations,
            "base_goal": roster[name][0],
            **matches[name],
        }
        for name in roster
    ]
    rows[0]["shared_engine_steps"] = steps
    return rows


def _play_assignment(job):
    from colonist_rl import destination_roads, road_award_defense

    board, seat, selected = job
    recipe, victim = STACK_ARMS[selected]
    hooks = {
        "base": (),
        "roads": (destination_roads.destination_evaluator,),
        "defense": (road_award_defense.defense_evaluator,),
        "both": (destination_roads.destination_evaluator, road_award_defense.defense_evaluator),
    }
    rows = []
    for table in TABLES:
        controls = {"raw": ("raw", False, ()), "knight_city": ("knight_city", False, ())}
        planners = {
            arm: ("raw", victim, factories)
            for arm, factories in hooks.items()
            if arm != "base" or selected != "raw"
        }
        if recipe:
            games = _group(board, seat, table, False, controls)
            games.extend(_group(board, seat, table, True, planners))
        else:
            games = _group(board, seat, table, False, controls | planners)
        if selected == "raw":
            raw = next(g for g in games if g["arm"] == "raw")
            duplicate = {k: v for k, v in raw.items() if k != "shared_engine_steps"}
            games.append({**duplicate, "arm": "base", "shared_raw_control": True})
        rows.extend(games)
    _verify(rows)
    return rows


def _verify(rows):
    for a, b in combinations(rows, 2):
        if (a["board"], a["seat"], a["chance_seed"]) != (b["board"], b["seat"], b["chance_seed"]):
            raise ValueError("board assignment did not preserve the chance stream")
        validate_pair(a, b)
    for table in TABLES:
        arm = {r["arm"]: r for r in rows if r["table"] == table}
        for name in ("roads", "defense", "both"):
            row, base = arm[name], arm["base"]
            if row["setup"] != base["setup"]:
                raise ValueError("planning hooks changed the matched opening")
            if not row["evaluator_activations"]:
                validate_pair(row, base, identity=True)
                if (row["rolls"], row["focal_vp"]) != (base["rolls"], base["focal_vp"]):
                    raise ValueError("zero-activation planning hooks changed gameplay")


def summarize(rows):
    keyed = {(r["board"], r["seat"], r["table"], r["arm"]): r for r in rows}
    expected = {(b, s, t, arm) for b in BOARDS for s in range(4) for t in TABLES for arm in ARMS}
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("expected a complete six-arm panel")
    for board in BOARDS:
        for seat in range(4):
            _verify([keyed[board, seat, table, arm] for table in TABLES for arm in ARMS])
    report = {}
    for label, tables in (("pooled", TABLES), *((t, (t,)) for t in TABLES)):
        arms = {}
        for name in ARMS:
            games = [r for r in rows if r["arm"] == name and r["table"] in tables]
            arms[name] = {
                "games": len(games),
                "wins": sum(g["won"] for g in games),
                "mean_vp": mean(g["focal_vp"] for g in games),
                "evaluator_activations": sum(g["evaluator_activations"] for g in games),
                "different_trace_vs_base": sum(
                    g["trace_sha256"]
                    != keyed[g["board"], g["seat"], g["table"], "base"]["trace_sha256"]
                    for g in games
                ),
                "shared_raw_controls": sum(g.get("shared_raw_control", False) for g in games),
            }
        effects = {f"{a}_minus_{b}": contrast(keyed, BOARDS, tables, a, b) for a, b in COMPARISONS}
        deltas = [
            a - b
            for a, b in zip(
                effects["both_minus_defense"]["board_pair_sums"],
                effects["roads_minus_base"]["board_pair_sums"],
                strict=True,
            )
        ]
        report[label] = {
            "arms": arms,
            "effects": effects,
            "interaction": {
                "win_rate_difference": sum(deltas) / (4 * len(BOARDS) * len(tables)),
                "board_pair_sums": deltas,
                "board_bootstrap_95": _interval([d / len(tables) for d in deltas]),
            },
        }
    report["simulation"] = {
        "post_setup_engine_steps": sum(r.get("shared_engine_steps", 0) for r in rows),
        "post_setup_steps_if_run_separately": sum(r["steps"] - 16 for r in rows),
    }
    return report


def run(out, stack, workers):
    refs = {name: _hash(stack / name) for name in ("protocol.json", "summary.json")}
    selected = json.loads((stack / "summary.json").read_bytes())["selected_base"]
    if selected not in STACK_ARMS:
        raise ValueError("unknown frozen stack base")
    source = _sources()
    out.mkdir(parents=True, exist_ok=False)
    (out / "cases").mkdir()
    _write(
        out / "protocol.json",
        {
            "boards": BOARDS,
            "tables": TABLES,
            "selected_base": selected,
            "base_options_recipe_victim": STACK_ARMS[selected],
            "stack_file_hashes": refs,
            "source": source,
            "workers": workers,
            "no_offers": True,
            "primary": "victory rate on mixed opponents, both vs base and single-score arms",
            "share_raw_control_if_same_recipe_victim_and_goal": True,
            "share_identical_post_setup_action_prefixes": True,
        },
    )
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for games in pool.map(
            _play_assignment, ((b, s, selected) for b in BOARDS for s in range(4))
        ):
            first = games[0]
            _write(out / "cases" / f"{first['board']}-{first['seat']}.json", games)
            rows.extend(games)
            if len(rows) % 48 == 0:
                print(f"Shared planner matches {len(rows)}/576", flush=True)
    if source != _sources() or refs != {name: _hash(stack / name) for name in refs}:
        raise ValueError("frozen base or scorer source changed during evaluation")
    _write(out / "summary.json", summarize(json.loads(json.dumps(rows))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stack", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=3)
    args = parser.parse_args()
    run(args.out, args.stack, args.workers)


if __name__ == "__main__":
    main()
