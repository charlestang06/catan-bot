"""Capture public one-rotation scoring features on the frozen stock-v8 archive."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.incoming_trade_risk import _bounded_hands, point_build_options
from colonist_rl.planner.monopoly_policy import _development_points, _unseen_development
from colonist_rl.planner.opening_portfolios import _port_ratios
from colonist_rl.race_ssl import ForecastRow, _per_roll, analytic_forecast, public_forecast_view
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "v8-mid-late-priorities"
PREVIOUS = runpy.run_path(str(PRIOR / "agent/audit.py"))
ARENA = PREVIOUS["ARENA"]
RECIPES = {
    k: tuple(PUBLIC_BUILD_COSTS[k]) for k in ("BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD")
}
DICE = np.random.default_rng(811206).integers(1, 7, (2, 32, 3)).sum(axis=0)
SAMPLE_HANDS = lru_cache(maxsize=2048)(_bounded_hands)
FEATURES = (
    "vp",
    "development_count",
    "resources",
    "distance",
    "yield",
    "city",
    "settlement",
    "road_award",
    "army_possible",
    "card_finish",
    "card_plus_one",
    "funded_point_share",
    "route_finish",
)


def public_rival(view, player, distance, unseen):
    assert not view.beliefs and view.bank is None
    points, cards = player.victory_points, player.development_count
    seat = player.player_id
    by_roll = np.array(_per_roll(view, seat))
    weights = [6 - abs(r - 7) for r in range(2, 13)]
    production = float(np.dot(weights, by_roll.sum(axis=1)) / 36)
    options = dict(point_build_options(view, seat))
    city = RECIPES["BUILD_CITY"] in options
    settlement = RECIPES["BUILD_SETTLEMENT"] in options
    road_award = RECIPES["BUILD_ROAD"] in options
    holder = next((p for p in view.players if p.has_largest_army), None)
    army = bool(
        cards
        and not player.has_largest_army
        and player.played_knights + 1 >= (max(3, holder.played_knights + 1) if holder else 3)
    )
    bonus = _development_points(view, player, unseen)
    gap = view.rules.victory_points - points
    p0 = sum(p for x, p in bonus.items() if x >= gap)
    p1 = sum(p for x, p in bonus.items() if x + 1 >= gap)
    cap = tuple(n - own for n, own in zip(view.rules.bank_resources, view.hand, strict=True))
    samples = SAMPLE_HANDS((0, 0, 0, 0, 0), cap, player.resource_count)
    assert samples
    # Midpoints through the ranked public hand-composition sample with no private observations.
    hand = np.asarray(samples)[((np.arange(32) + 0.5) * len(samples) / 32).astype(int)]
    inventory = hand + by_roll[DICE[:, :distance] - 2].sum(axis=1)
    ratios = np.array(_port_ratios(view, seat))
    gain = np.zeros(32, dtype=int)
    for cost, value in options.items():
        balance = inventory - np.array(cost)
        affordable = (np.maximum(balance, 0) // ratios).sum(axis=1) >= np.maximum(-balance, 0).sum(
            axis=1
        )
        gain = np.maximum(gain, affordable * value)
    finish = sum(
        p * np.mean(points + gain + x >= view.rules.victory_points) for x, p in bonus.items()
    )
    values = [
        points,
        cards,
        player.resource_count,
        distance,
        production,
        int(city),
        int(settlement),
        int(road_award),
        int(army),
        float(p0),
        float(p1),
        float(np.mean(gain > 0)),
        float(finish),
    ]
    # The rival-win component of the existing race_ssl.analytic_forecast at an END_TURN.
    likely_stock = player.resource_count + len(view.players) * production
    nominal_gain = min(0.8, likely_stock / (18 if city or settlement else 45))
    heuristic = nominal_gain if gap <= 1 else nominal_gain * min(0.5, 0.1 * cards) ** (gap - 1)
    return values, heuristic


def collect(original, verify_analytic=False):
    slot = {k: original[k] for k in ("seat", "board", "field", "layout", "chance")}
    seat = slot["seat"]
    ends = []

    class Capture(ChanceTape):
        def step(self, driver, view, action):
            if view.player_id == seat and action.kind == "END_TURN":
                assert view.context.turn_owner == seat and view.context.has_rolled
                public = public_forecast_view(view)
                unseen = _unseen_development(public)
                snapshots = [
                    public_rival(public, public.players[(seat + j) % 4], j, unseen)
                    for j in (1, 2, 3)
                ]
                for j, rival in enumerate((public.players[(seat + j) % 4] for j in (1, 2, 3)), 1):
                    assert rival.player_id == (seat + j) % 4
                stats, analytic = zip(*snapshots, strict=True)
                if verify_analytic:
                    ref = ForecastRow(public, public.legal_actions.index(action), None)
                    assert np.isclose(
                        1 - np.prod(1 - np.array(analytic)), analytic_forecast(ref).rival_win
                    )
                ends.append({"turn": view.context.turn_number, "x": stats, "geometry": analytic})
            return super().step(driver, view, action)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": shim}),
        patch.dict(run.__globals__, {"ChanceTape": Capture}),
    ):
        game, _ = run(slot, "stock")
    assert ARENA["encode"](game) == ARENA["encode"](original["stock"])
    assert ends and all(b["turn"] - a["turn"] == 4 for a, b in pairwise(ends))
    winner_offset = (game["winner"] - seat) % 4
    if winner_offset:
        assert 0 <= game["turn"] - ends[-1]["turn"] <= 3
    return {
        **slot,
        "stock_trace": game["trace"],
        "final_class": winner_offset,
        "terminal_turn": game["turn"],
        "ends": ends,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check", "replay"])
    p.add_argument("--workers", default=2, type=int)
    args = p.parse_args()
    originals = PREVIOUS["archived"]()
    path = HERE / "end-turns.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(collect, originals), 1):
                rows.append(row)
                if i % 64 == 0:
                    print(f"Reproduced {i} of 512 boards", flush=True)
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    rows = [json.loads(line) for line in gzip.decompress(path.read_bytes()).splitlines()]
    for row, game in zip(rows, originals, strict=True):
        assert row["layout"] == game["layout"] and row["stock_trace"] == game["stock"]["trace"]
        assert row["final_class"] == (game["stock"]["winner"] - game["seat"]) % 4
    if args.mode == "replay":
        _configure_worker()
        for orig, row in zip(originals[:2], rows[:2], strict=True):
            assert ARENA["encode"](collect(orig, verify_analytic=True)) == ARENA["encode"](row)
    print(len(rows), sum(len(r["ends"]) for r in rows))


if __name__ == "__main__":
    main()
