"""Can the exact city upgrade accelerate acquisition of a named settlement?"""

import argparse
import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from types import ModuleType
from unittest.mock import patch

import numpy as np
from candidate import CITY, CITY_COST, ROAD, SETTLE, economic, geometry
from study import ARENA, HERE, encode, sha

from colonist_rl.contracts import Building
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_plan_value import ROAD_COST, SETTLEMENT_COST, first_affordable
from colonist_rl.planner.settlement_arrival import _income
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

ARMS = ("stock", "upgrade", "pursue")
ARCHIVE = HERE.parents[1] / "v8-conditional-settlement/arena"


def forecast(view, stock, focal):
    ctx = view.context
    if (
        stock.kind != CITY
        or ctx.kind != "PLAY_TURN"
        or not ctx.has_rolled
        or ctx.free_roads
        or ctx.offer
        or ctx.turn_owner != view.player_id
        or not 4 <= view.own_victory_points <= 6
        or focal._finisher.certified_action is stock
        or immediate_win_action(view) is stock
    ):
        return None
    own, rivals = geometry(view)
    if max(p.victory_points for p in rivals) > 8:
        return None
    cities = sorted(a.target for a in view.legal_actions if a.kind == CITY)
    if len(cities) < 2:
        return None
    board, _, ratios, income = economic(view)
    unbuildable = settlement_exclusion(view.board, view.buildings)
    direct = set(connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id))
    roads = (
        connectable_road_edges(view.board, view.buildings, view.roads, view.player_id)
        if own.roads_left
        else ()
    )
    paths = [(None, s) for s in sorted(direct)]
    paths.extend(
        (r, s) for r in roads for s in view.board.edges[r] if s not in direct | unbuildable
    )
    if not paths:
        return None
    threatened = set()
    for p in rivals:
        if p.settlements_left and p.resource_count >= 4:
            for v in connected_settlement_sites(
                view.board, view.buildings, view.roads, p.player_id
            ):
                threatened.update((v, *board.edges_by_neighbor[v]))
    scores = {}
    for city in cities:
        holdings = (
            np.asarray(view.hand)
            - CITY_COST
            + income
            + _income(view, board, [Building(city, view.player_id)])
        )
        assert min(np.asarray(view.hand) - CITY_COST) >= 0
        arrivals = {
            distance: first_affordable(holdings, SETTLEMENT_COST + distance * ROAD_COST, ratios)
            for distance in {int(e is not None) for e, _ in paths}
        }
        options = []
        for edge, site in paths:
            direct_price = arrivals[int(edge is not None)]
            if site in threatened and direct_price[0] != 0:
                continue
            options.append(
                {
                    "city": city,
                    "site": site,
                    "edge": edge,
                    "time": float(direct_price.mean()),
                    "settlement_pips": int(board.pips[site].sum()),
                    "city_pips": int(board.pips[city].sum()),
                }
            )
        if options:
            scores[city] = min(options, key=lambda p: order(p, stock.target))
    if stock.target not in scores or len(scores) < 2:
        return None
    best = min(scores.values(), key=lambda p: order(p, stock.target))
    prior = scores[stock.target]
    return {
        "version": ctx.version,
        "turn": ctx.turn_number,
        "own": view.own_victory_points,
        "hand": list(view.hand),
        "stock": prior,
        "alternate": best,
        "changed": prior["time"] - best["time"] >= 0.25,
    }


def order(p, stock):
    return (
        p["time"],
        p["city"] != stock,
        p["edge"] is not None,
        -p["settlement_pips"],
        -p["city_pips"],
        p["site"],
        p["city"],
        p["edge"] if p["edge"] is not None else -1,
    )


def pursue(view, stock, focal, root, stats):
    ctx = view.context
    if (
        ctx.kind != "PLAY_TURN"
        or ctx.turn_owner != view.player_id
        or not ctx.has_rolled
        or ctx.free_roads
        or ctx.offer
    ):
        return stock, True
    own, rivals = geometry(view)
    if (
        max(p.victory_points for p in rivals) > 8
        or ctx.turn_number > root["turn"] + 12
        or view.own_victory_points >= root["own"] + 2
    ):
        return stock, False
    if focal._finisher.certified_action is stock or immediate_win_action(view) is stock:
        return stock, False
    target = root["alternate"]["site"]
    if not own.settlements_left or target in settlement_exclusion(view.board, view.buildings):
        return stock, False
    if target in connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id):
        goal = (SETTLE, target)
    else:
        edge = root["alternate"]["edge"]
        if not own.roads_left or edge not in connectable_road_edges(
            view.board, view.buildings, view.roads, view.player_id
        ):
            return stock, False
        goal = (ROAD, edge)
    move = next((a for a in view.legal_actions if (a.kind, a.target) == goal), None)
    if move is not None:
        stats["target_steps"] += 1
        stats["override"] += int(move is not stock)
        return move, goal[0] != SETTLE
    return stock, True


def branch(driver, focal, root, arm, seed):
    driver, focal = deepcopy((driver, focal))
    tape = ChanceTape(seed, driver, reuse_observations=True)
    deck = sha(encode(driver.env.game.state.development_listdeck))
    hit = None
    stats = Counter()
    active = arm == "pursue"
    for n in range(5000):
        if n:
            driver.maybe_offer(focal_policy=focal)
        view = driver.view
        if not n:
            expected = root["stock" if arm == "stock" else "alternate"]["city"]
            move = next(a for a in view.legal_actions if a.kind == CITY and a.target == expected)
        elif view.player_id == driver.learner:
            move = focal.act(view)
            if active:
                move, active = pursue(view, move, focal, root, stats)
        else:
            move = driver.opponent_action()
        assert any(a is move for a in view.legal_actions)
        if (move.kind, move.target, view.player_id) == (
            SETTLE,
            root["alternate"]["site"],
            driver.learner,
        ):
            assert hit is None and (view.context.turn_number - root["turn"]) % 4 == 0
            hit = (view.context.turn_number - root["turn"]) // 4
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner is not None
            points = [driver.env.observe(s).own_victory_points for s in range(4)]
            assert points[result.winner] >= 10 and points == list(driver.env._actual_vp())
            return {
                "winner": result.winner,
                "points": points,
                "hit": hit,
                "deck": deck,
                "rolls": tape.rolls,
                "stats": stats,
            }
    raise RuntimeError("unresolved game")


def collect(row):
    slot = {k: row[k] for k in ("board", "seat", "field", "layout", "chance")}
    root = None
    futures = []
    actors = []

    def player():
        p = PlannerPolicy()
        actors.append(p)
        return p

    class Observe(ChanceTape):
        def step(self, driver, view, action):
            nonlocal root
            if root is None and view.player_id == slot["seat"]:
                root = forecast(view, action, actors[0])
                if root and root["changed"]:
                    for index in range(2):
                        seed = ARENA["_key"](811222, slot["board"], slot["seat"], index)
                        arms = {a: branch(driver, actors[0], root, a, seed) for a in ARMS}
                        for a in ARMS[1:]:
                            assert arms[a]["deck"] == arms["stock"]["deck"]
                            assert all(
                                x == y for x, y in zip(arms[a]["rolls"], arms["stock"]["rolls"])
                            )
                        for r in arms.values():
                            del r["rolls"]
                        futures.append({"seed": seed, **arms})
            return super().step(driver, view, action)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(run.__globals__, {"ChanceTape": Observe, "PlannerPolicy": player}),
    ):
        stock, _ = run(slot, "stock")
    assert encode(stock) == encode(row["stock"])
    return {**slot, "trace": stock["trace"], "root": root, "futures": futures}


def summarize(rows):
    result = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field == "all" or r["field"] == field]
        changed = [r for r in group if r["futures"]]
        counts = {}
        for arm in ARMS:
            counts[arm] = {
                "wins": 0,
                "site_by_three": 0,
                "ever": 0,
                "gained": 0,
                "lost": 0,
                "additional_pursuit_actions": 0,
            }
            c = counts[arm]
            for r in changed:
                for f in r["futures"]:
                    x = f[arm]
                    won = x["winner"] == r["seat"]
                    prior = f["stock"]["winner"] == r["seat"]
                    c["wins"] += won
                    c["site_by_three"] += x["hit"] is not None and x["hit"] <= 3
                    c["ever"] += x["hit"] is not None
                    c["gained"] += won and not prior
                    c["lost"] += prior and not won
                    c["additional_pursuit_actions"] += x["stats"].get("override", 0)
        result[field] = {
            "boards": len(group),
            "eligible": sum(r["root"] is not None for r in group),
            "changed": len(changed),
            "paired_futures": sum(len(r["futures"]) for r in changed),
            "counts": counts,
        }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    archive = gzip.decompress((ARCHIVE / "confirmation-games.jsonl.gz").read_bytes())
    assert (
        sha(archive)
        == json.loads((ARCHIVE / "confirmation-summary.json").read_bytes())["journal_sha256"]
    )
    originals = list(map(json.loads, archive.splitlines()))[384:448]
    assert len({r["layout"] for r in originals}) == 64
    assert set(Counter((r["seat"], r["field"]) for r in originals).values()) == {8}
    spec = {
        "archive_sha256": sha(archive),
        "layout_ids": [r["layout"] for r in originals],
        "source_hashes": {
            x: sha((HERE / x).read_bytes())
            for x in ("city_to_site.py", "CITY-TO-SITE.md", "candidate.py", "study.py")
        },
    }
    lock = HERE / "city-to-site-freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        ARENA["dump"](lock, spec)
        return
    assert spec == json.loads(lock.read_bytes())
    target = HERE / "city-to-site-games.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(collect, originals):
                rows.append(r)
                if len(rows) % 8 == 0:
                    print("Completed", len(rows), "/ 64", flush=True)
        raw = b"".join(encode(r) + b"\n" for r in rows)
        target.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(target.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    assert all(
        r["trace"] == a["stock"]["trace"] and r["layout"] == a["layout"]
        for r, a in zip(rows, originals, strict=True)
    )
    output = {"journal_sha256": sha(raw), "groups": summarize(rows)}
    summary = HERE / "city-to-site-summary.json"
    if args.mode == "run":
        ARENA["dump"](summary, output)
    else:
        assert output == json.loads(summary.read_bytes())
    if args.mode == "replay":
        _configure_worker()
        exemplar = next(
            ((r, o) for r, o in zip(rows, originals, strict=True) if r["futures"]),
            (rows[0], originals[0]),
        )
        assert encode(exemplar[0]) == encode(collect(exemplar[1]))
    print(json.dumps(output))


if __name__ == "__main__":
    main()
