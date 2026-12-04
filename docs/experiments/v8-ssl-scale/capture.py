"""Collect one public end-turn sequence per independent stock-v8 game."""

import argparse
import gzip
import itertools
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner.opening_portfolios import _port_ratios
from colonist_rl.race_ssl import _per_roll, public_forecast_view
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "v8-strategic-continuations/forecast"
CAPTURE = runpy.run_path(str(PILOT / "capture.py"))
ARENA = CAPTURE["ARENA"]
DICE = np.random.default_rng(74012).integers(1, 7, size=(2, 96, 3)).sum(0)
DICE_P = (6 - abs(np.arange(2, 13) - 7)) / 36
COSTS = np.array(
    [
        PUBLIC_BUILD_COSTS[k]
        for k in ("BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD")
    ]
)
FIRST = 1013000000


def features(view):
    public = public_forecast_view(view)
    unseen = CAPTURE["_unseen_development"](public)
    results = []
    for distance in (1, 2, 3):
        seat = (view.player_id + distance) % 4
        rival = view.players[seat]
        base, _ = CAPTURE["public_rival"](public, rival, distance, unseen)
        belief = next(b for b in view.beliefs if b.player_id == seat)
        assert sum(belief.lower) <= rival.resource_count <= sum(belief.upper)
        # Only the focal observer's public resource accounting enters these bounds.
        hands = CAPTURE["SAMPLE_HANDS"](belief.lower, belief.upper, rival.resource_count)
        assert hands
        sample = np.asarray(hands)[np.arange(len(DICE)) * len(hands) // len(DICE)]
        yields = np.array(_per_roll(public, seat))
        stock = sample + yields[DICE[:, :distance] - 2].sum(1)
        rates = np.array(_port_ratios(public, seat))
        balance = stock[:, None, :] - COSTS
        direct = (balance >= 0).all(2).mean(0)
        bank = ((np.maximum(balance, 0) // rates).sum(2) >= np.maximum(-balance, 0).sum(2)).mean(0)
        extra = [
            *belief.expected,
            *belief.variance,
            *(DICE_P @ yields),
            *rates,
            *direct,
            *bank,
            rival.longest_road,
            rival.played_knights,
            int(rival.has_longest_road),
            int(rival.has_largest_army),
            rival.settlements_left,
            rival.roads_left,
            rival.cities_left,
            public.own_victory_points,
            public.context.turn_number,
            *unseen,
        ]
        results.append([round(float(x), 7) for x in (*base, *extra)])
    return results


def collect(job):
    slot, folder, archived = job
    path = folder / f"{slot['board']}.json.gz"
    if path.exists():
        return
    seat = slot["seat"]
    ends = []

    class Observer(ChanceTape):
        def step(self, driver, view, action):
            if view.player_id == seat and action.kind == "END_TURN":
                assert view.context.has_rolled and view.context.turn_owner == seat
                ends.append({"turn": view.context.turn_number, "x": features(view)})
            return super().step(driver, view, action)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(run.__globals__, {"ChanceTape": Observer}),
    ):
        game, _ = run(slot, "stock")
    final = (game["winner"] - seat) % 4
    assert ends and all(b["turn"] - a["turn"] == 4 for a, b in itertools.pairwise(ends))
    if archived:
        assert game["trace"] == archived["stock_trace"] and final == archived["final_class"]
        assert len(ends) == len(archived["ends"])
        for end, old in zip(ends, archived["ends"], strict=True):
            assert end["turn"] == old["turn"] and np.allclose(
                np.array(end["x"])[:, :13], old["x"], atol=1e-7
            )
    row = dict(**slot, ends=ends, final_class=final, stock_trace=game["trace"])
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(ARENA["encode"](row), compresslevel=2, mtime=0))
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--new-games", type=int, default=2048)
    parser.add_argument("--pilot-games", type=int, default=512)
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    archived = list(
        map(json.loads, gzip.decompress((PILOT / "end-turns.jsonl.gz").read_bytes()).splitlines())
    )
    slots = [
        ({k: r[k] for k in ("board", "field", "seat", "layout", "chance")}, args.folder, r)
        for r in archived[: args.pilot_games]
    ]
    env = ARENA["corrected_game"]()
    for i in range(args.new_games):
        board = FIRST + i
        seat = i // 2 % 4
        slot = {
            "board": board,
            "seat": seat,
            "field": ARENA["FIELDS"][i % 2],
            "layout": ARENA["layout"](env.reset(board).board),
            "chance": ARENA["_key"](board, 1013000, seat),
        }
        slots.append((slot, args.folder, None))
    assert len(slots) == len({s["layout"] for s, _, _ in slots})
    jobs = [j for j in slots if not (args.folder / f"{j[0]['board']}.json.gz").exists()]
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        for i, _ in enumerate(pool.map(collect, jobs), 1):
            if i % 64 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} games captured", flush=True)


if __name__ == "__main__":
    main()
