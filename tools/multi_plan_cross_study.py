"""Cross destination and held-road scoring inside the same public turn search."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path
from statistics import mean

from tools.joint_strategy_study import validate_pair
from tools.opening_robber_stack_study import ARMS as STACK_ARMS
from tools.opening_robber_stack_study import ROOT, TABLES, bind_source, play
from tools.race_teacher_study import _interval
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
        "src/colonist_rl/destination_roads.py",
        "src/colonist_rl/road_award_defense.py",
        "src/colonist_rl/road_continuation.py",
        "tools/multi_plan_cross_study.py",
    )
    return {**bind_source(), **{name: _hash(ROOT / name) for name in names}}


def _play_assignment(job):
    from colonist_rl.destination_roads import destination_evaluator
    from colonist_rl.road_award_defense import defense_evaluator

    board, seat, selected = job
    recipe, victim = STACK_ARMS[selected]
    hooks = {
        "base": (),
        "roads": (destination_evaluator,),
        "defense": (defense_evaluator,),
        "both": (destination_evaluator, defense_evaluator),
    }
    rows = []
    for table in TABLES:
        fixed = play(board, seat, table, "raw", recipe=False, victim=False, chance_domain=202)
        rows.append(fixed)
        rows.append(
            play(
                board,
                seat,
                table,
                "knight_city",
                recipe=False,
                victim=False,
                goal="knight_city",
                chance_domain=202,
            )
        )
        for arm, factories in hooks.items():
            if arm == "base" and selected == "raw":
                rows.append({**fixed, "arm": arm, "shared_raw_control": True})
            else:
                rows.append(
                    play(
                        board,
                        seat,
                        table,
                        arm,
                        recipe=recipe,
                        victim=victim,
                        factories=factories,
                        chance_domain=202,
                    )
                )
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
