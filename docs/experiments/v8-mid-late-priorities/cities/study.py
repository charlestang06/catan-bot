"""Fork the exact site of v8's first eligible midgame city on each archived board."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import board_production, first_affordable, maritime_ratios
from colonist_rl.planner.settlement_arrival import _income
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "v8-conditional-settlement"
FORKS = runpy.run_path(str(PREVIOUS / "forks/study.py"))
ARENA = FORKS["arena"]
COST = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])
ARMS = ("stock", "city_chain")


def forecasts(view, stock, focal):
    if (
        stock.kind != "BUILD_CITY"
        or view.context.kind != "PLAY_TURN"
        or not view.context.has_rolled
        or view.context.free_roads
        or view.context.offer
        or not 4 <= view.own_victory_points <= 6
        or focal._finisher.certified_action is stock
    ):
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    if own.cities_left < 2 or max(p.victory_points for p in view.players if p != own) > 8:
        return None
    sites = sorted(a.target for a in view.legal_actions if a.kind == "BUILD_CITY")
    if len(sites) < 2:
        return None
    board = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == view.player_id]
    assert set(sites) <= {b.vertex for b in homes if b.level == 1}
    ratios = maritime_ratios(board.ports, (b.vertex for b in homes))
    hand = np.asarray(view.hand) - COST
    assert min(hand) >= 0
    estimates = {}
    for site in sites:
        buildings = [replace(b, level=2) if b.vertex == site else b for b in homes]
        income = _income(view, board, buildings)
        turns = first_affordable(hand + income, COST, ratios)
        estimates[site] = {"turns": float(turns.mean()), "pips": board.pips[site].tolist()}
    best = min(sites, key=lambda site: (estimates[site]["turns"], site))
    chosen = (
        best
        if estimates[stock.target]["turns"] - estimates[best]["turns"] >= 0.25
        else stock.target
    )
    return {
        "stock": stock.target,
        "city_chain": chosen,
        "estimates": estimates,
        "turn": view.context.turn_number,
        "version": view.context.version,
        "own_points": view.own_victory_points,
        "hand": list(view.hand),
    }


def future(driver, focal, site, seed):
    driver, focal = deepcopy((driver, focal))
    start = driver.view.context.turn_number
    tape = ChanceTape(seed, driver, reuse_observations=True)
    deck = ARENA["sha"](ARENA["encode"](driver.env.game.state.development_listdeck))
    next_city = None
    for step in range(5000):
        view = FORKS["offer"](driver, focal) if step else driver.view
        if step == 0:
            move = next(
                a for a in view.legal_actions if a.kind == "BUILD_CITY" and a.target == site
            )
        elif view.player_id == driver.learner:
            move = focal.act(view)
            if move.kind == "BUILD_CITY" and next_city is None:
                distance = view.context.turn_number - start
                assert distance >= 0 and distance % 4 == 0
                next_city = distance // 4
        else:
            move = driver.opponent_action()
        assert any(a is move for a in view.legal_actions)
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            return {
                **FORKS["terminal"](driver, result),
                "next_city": next_city,
                "deck": deck,
                "rolls": tape.rolls,
            }
    raise RuntimeError("Unresolved city continuation")


def collect(row):
    slot = {k: row[k] for k in ("board", "chance", "seat", "field", "layout")}
    decision = None
    pairs = []
    players = []

    def make_player():
        players.append(PlannerPolicy())
        return players[-1]

    class Observe(ChanceTape):
        def step(self, driver, view, action):
            nonlocal decision
            if decision is None and view.player_id == slot["seat"]:
                focal = players[0]
                decision = forecasts(view, action, focal)
                if decision and decision["stock"] != decision["city_chain"]:
                    for index in range(4):
                        seed = ARENA["_key"](810641, slot["board"], slot["seat"], index, 1)
                        pair = {arm: future(driver, focal, decision[arm], seed) for arm in ARMS}
                        assert pair["stock"]["deck"] == pair["city_chain"]["deck"]
                        assert all(
                            a == b
                            for a, b in zip(pair["stock"]["rolls"], pair["city_chain"]["rolls"])
                        )
                        for outcome in pair.values():
                            del outcome["rolls"]
                        pairs.append({"seed": seed, **pair})
            return super().step(driver, view, action)

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": shim}),
        patch.dict(run.__globals__, {"ChanceTape": Observe, "PlannerPolicy": make_player}),
    ):
        original, _ = run(slot, "stock")
    assert ARENA["encode"](original) == ARENA["encode"](row["stock"])
    return {**slot, "stock_trace": original["trace"], "decision": decision, "pairs": pairs}


def summarize(rows):
    grouped = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        changed = [r for r in group if r["pairs"]]
        ratios = {arm: {"wins": 0, "city_by_three": 0} for arm in ARMS}
        changes = []
        gained = lost = 0
        for r in changed:
            deltas = []
            for pair in r["pairs"]:
                for arm in ARMS:
                    result = pair[arm]
                    ratios[arm]["wins"] += int(result["winner"] == r["seat"])
                    ratios[arm]["city_by_three"] += int(
                        result["next_city"] is not None and result["next_city"] <= 3
                    )
                diff = int(pair["city_chain"]["winner"] == r["seat"]) - int(
                    pair["stock"]["winner"] == r["seat"]
                )
                gained += int(diff == 1)
                lost += int(diff == -1)
                deltas.append(diff)
            assert len(deltas) == 4
            changes.append(np.mean(deltas))
        ci = None
        if len(changes) > 1:
            sample = (
                np.random.default_rng(810641).choice(changes, (20000, len(changes))).mean(axis=1)
            )
            ci = (100 * np.quantile(sample, [0.025, 0.975])).tolist()
        grouped[field] = {
            "boards": len(group),
            "eligible": sum(bool(r["decision"]) for r in group),
            "changed": len(changed),
            "paired_futures": len(changed) * 4,
            **ratios,
            "gained": gained,
            "lost": lost,
            "board_bootstrap_95_pp": ci,
        }
    return grouped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["run", "check", "replay"])
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    path = PREVIOUS / "arena/confirmation-games.jsonl.gz"
    raw = gzip.decompress(path.read_bytes())
    assert (
        ARENA["sha"](raw)
        == json.loads((PREVIOUS / "arena/confirmation-summary.json").read_bytes())["journal_sha256"]
    )
    archived = [json.loads(line) for line in raw.splitlines()][:64]
    journal = HERE / "boards.jsonl.gz"
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(collect, archived))
        journal.write_bytes(
            gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
        )
    raw = gzip.decompress(journal.read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    for row, original in zip(rows, archived, strict=True):
        assert (
            row["board"] == original["board"] and row["stock_trace"] == original["stock"]["trace"]
        )
    summary = {"journal_sha256": ARENA["sha"](raw), "groups": summarize(rows)}
    if args.phase == "run":
        ARENA["dump"](HERE / "summary.json", summary)
    else:
        assert json.loads((HERE / "summary.json").read_bytes()) == summary
    if args.phase == "replay":
        _configure_worker()
        for field in ("peers", "mixed"):
            entry = next(
                (
                    (r, a)
                    for r, a in zip(rows, archived, strict=True)
                    if r["field"] == field and r["pairs"]
                ),
                None,
            )
            if entry:
                assert ARENA["encode"](collect(entry[1])) == ARENA["encode"](entry[0])
    print(json.dumps(summary["groups"]))


if __name__ == "__main__":
    main()
