"""Test only the first-settlement recipe choice on two crossed tables."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.joint_strategy import GuardedStrategy, first_placement
from colonist_rl.race_action_effects import _key
from colonist_rl.simulator import corrected_game
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.turn_win_study import _write

BOARDS = tuple(range(169192000, 169192012))
TABLES = ("heuristics", "mixed")
ARMS = ("raw", "recipe")
ROOT = Path(__file__).resolve().parents[1]


def _shared_rolls(left, right):
    if any(a != b for a, b in zip(left, right)):
        raise ValueError("shared rolls disagree at a common turn")


def validate_pair(raw, recipe):
    _shared_rolls(raw["rolls"], recipe["rolls"])
    if raw["first_pick"] == recipe["first_pick"] and any(
        raw[k] != recipe[k] for k in ("setup", "trace_sha256", "rolls", "winner", "focal_vp")
    ):
        raise ValueError("an unchanged first pick must reproduce the exact full trace and outcome")


def _game(board, seat, table, arm, chance_seed):
    driver = new_match(board, seat, table)
    opening_view = None

    def select(view, incumbent):
        nonlocal opening_view
        if opening_view is None:
            if view.context.kind != "BUILD_INITIAL_SETTLEMENT":
                raise ValueError("the first focal setup action must place a settlement")
            opening_view = observation_to_dict(replace(view, bank=None, beliefs=()))
        return first_placement(view, incumbent, arm)

    after_setup, journal = play_setup(driver, select)
    focal_setup = [row for row in journal if row["actor"] == seat]
    if len(focal_setup) != 4 or any(
        row["action"] != row["incumbent"] for i, row in enumerate(focal_setup) if i or arm == "raw"
    ):
        raise ValueError("only recipe's initial settlement can differ from its raw incumbent")
    tape = ChanceTape(chance_seed, driver)
    result = finish_game(driver, GuardedStrategy("raw"), tape)
    return {
        "opening_view": opening_view,
        "first_pick": focal_setup[0]["action"]["target"],
        "setup_end_turn": after_setup.context.turn_number,
        "setup": journal,
        **result,
    }


def _seat(job):
    board, seat = job
    seed = _key(board, 169192, seat)
    games = {}
    for table in TABLES:
        raw, recipe = (_game(board, seat, table, arm, seed) for arm in ARMS)
        if raw["opening_view"] != recipe["opening_view"]:
            raise ValueError("the initial focal settlement needs the identical public menu")
        validate_pair(raw, recipe)
        games[table] = {"raw": raw, "recipe": recipe}
    for left, right in combinations([g for a in games.values() for g in a.values()], 2):
        _shared_rolls(left["rolls"], right["rolls"])
    return {"board": board, "seat": seat, "chance_seed": seed, "tables": games}


def _contrast(board_deltas):
    rng = np.random.default_rng(169192)
    values = rng.choice(board_deltas, size=(8_000, len(board_deltas))).mean(axis=1)
    return {
        "difference": mean(board_deltas),
        "board_bootstrap_95": np.quantile(values, (0.025, 0.975)).tolist(),
        "board_deltas": board_deltas,
    }


def _arm_summary(games):
    return {
        "games": len(games),
        "wins": sum(game["won"] for game in games),
        "mean_final_vp": mean(game["focal_vp"] for game in games),
        "mean_steps": mean(game["steps"] for game in games),
        "mean_builds_road_city_settlement": [
            mean(game["focal_actions"].get(kind, 0) for game in games)
            for kind in ("BUILD_ROAD", "BUILD_CITY", "BUILD_SETTLEMENT")
        ],
        "mean_knights_played": mean(g["focal_actions"].get("PLAY_KNIGHT_CARD", 0) for g in games),
        "city_by_opening_32_table_turns": sum(
            g["first_city_turn"] is not None and g["first_city_turn"] < g["setup_end_turn"] + 32
            for g in games
        ),
        "settlement_by_opening_32_table_turns": sum(
            g["first_settlement_turn"] is not None
            and g["first_settlement_turn"] < g["setup_end_turn"] + 32
            for g in games
        ),
        "final_largest_army": sum(g["final_largest_army"] for g in games),
        "final_longest_road": sum(g["final_longest_road"] for g in games),
    }


def summarize(packets):
    places = {(p["board"], p["seat"]): p for p in packets}
    expected = {(board, seat) for board in BOARDS for seat in range(4)}
    if len(packets) != len(expected) or set(places) != expected:
        raise ValueError("expected the complete crossed board/seat panel")
    by_table = {}
    for table in TABLES:
        outcomes = {key: packet["tables"][table] for key, packet in places.items()}
        gains = []
        losses = []
        changed = []
        for (board, seat), row in outcomes.items():
            raw, recipe = (row[arm] for arm in ARMS)
            if raw["first_pick"] != recipe["first_pick"]:
                changed.append([board, seat])
            if recipe["won"] != raw["won"]:
                (gains if recipe["won"] else losses).append([board, seat])
        deltas = {
            metric: [
                mean(
                    int(outcomes[board, seat]["recipe"][metric])
                    - int(outcomes[board, seat]["raw"][metric])
                    for seat in range(4)
                )
                for board in BOARDS
            ]
            for metric in ("won", "focal_vp")
        }
        by_table[table] = {
            "arms": {arm: _arm_summary([g[arm] for g in outcomes.values()]) for arm in ARMS},
            "changes": len(changed),
            "changed_boards": len({board for board, _ in changed}),
            "unchanged_identical_traces": len(outcomes) - len(changed),
            "gain": gains,
            "loss": losses,
            "recipe_minus_raw": {metric: _contrast(values) for metric, values in deltas.items()},
        }
    interaction = {}
    for metric in ("won", "focal_vp"):
        h, mixed = (by_table[table]["recipe_minus_raw"][metric]["board_deltas"] for table in TABLES)
        interaction[metric] = _contrast([b - a for a, b in zip(h, mixed, strict=True)])
    return {"boards": BOARDS, "tables": by_table, "mixed_minus_h_placement_effect": interaction}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_bindings():
    paths = (
        *sorted((ROOT / "src/colonist_rl").rglob("*.py")),
        Path(__file__),
        ROOT / "uv.lock",
        *(
            ROOT / "tools" / name
            for name in (
                "joint_strategy_match.py",
                "catan_wave_mixed_study.py",
                "turn_win_study.py",
            )
        ),
    )
    return {str(path.relative_to(ROOT)): _digest(path) for path in paths}


def run(out, workers):
    sources = source_bindings()
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "protocol.json",
        {
            "boards": BOARDS,
            "focal_seats": (0, 1, 2, 3),
            "tables": TABLES,
            "arms": ARMS,
            "post_setup_actor": "guarded raw",
            "dev_rng": "fixed shuffled deck from shared board-and-seat seed",
            "chance_seed": "BLAKE2b(board, 169192, seat), shared across placements and tables",
            "no_domestic_offers": True,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "workers": workers,
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "source_sha256": sources,
        },
    )
    packets, digests = [], {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_seat, ((b, s) for b in BOARDS for s in range(4))):
            name = f"{row['board']}-{row['seat']}.json"
            _write(out / name, row)
            digests[name] = _digest(out / name)
            packets.append(row)
            if len(packets) % 4 == 0:
                print(f"{len(packets) // 4}/{len(BOARDS)} boards complete", flush=True)
    if sources != source_bindings():
        raise ValueError("study source changed during gameplay")
    _write(out / "result.json", {**summarize(packets), "packet_sha256": digests})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/joint-strategy/placement"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
