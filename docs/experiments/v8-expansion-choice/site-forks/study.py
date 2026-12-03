"""Evaluate the two exact settlement choices from each observed first split."""
import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import arena

from colonist_rl.settlement_sites import connected_settlement_sites

DOMAIN = 996824
SOURCE = "a78697f610f16a03a9027427a55cbfbc69718c2115a4f96fb333e6463071d605"


def parent_rows():
    raw = gzip.decompress((HERE.parent / "screen-games.jsonl.gz").read_bytes())
    assert arena.sha(raw) == SOURCE
    rows = [r for r in map(json.loads, raw.splitlines()) if r["first_divergence"]]
    assert len(rows) == 8 and all(r["challenger"]["decisions"][0]["reason"] == "settle_other_site" for r in rows)
    return rows


def find_root(row):
    original = {}
    for arm in arena.ARMS:
        game, events = arena.run_game(row, arm)
        assert arena.encode(game) == arena.encode(row[arm])
        original[arm] = events
    stock = original["stock"]
    challenger = original["challenger"]
    cursor = next(i for i, (a, b) in enumerate(zip(stock, challenger)) if a != b)
    alternatives = [stock[cursor], challenger[cursor]]
    assert arena.encode(alternatives) == arena.encode(row["first_divergence"])
    assert stock[:cursor] == challenger[:cursor]

    board, seat, chance = (row[k] for k in ("board", "seat", "chance"))
    driver = arena.new_match(board, seat, "heuristics")
    roles = ["v8"] * 3 if row["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for n, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + n) % 4] = arena.PlannerPolicy() if role == "v8" else arena.Specialist(role, chance)
    focal = arena.PlannerPolicy()
    tape = arena.ChanceTape(chance, driver, reuse_observations=True)
    assert arena.sha(arena.encode(driver.env.game.state.development_listdeck)) == row["stock"]["deck"]
    prefix = []
    while len(prefix) <= cursor:
        before = driver.view
        driver.maybe_offer(focal_policy=focal)
        view = driver.view
        if before.context.version != view.context.version:
            offer = view.context.offer
            assert arena.validate_trade_offer(offer, before, before.context)
            prefix.append([before.context.version, before.context.turn_number, offer.proposer, "offer", asdict(offer)])
        move = focal.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(a is move for a in view.legal_actions)
        event = [view.context.version, view.context.turn_number, view.player_id, "act", asdict(move)]
        if len(prefix) == cursor:
            assert prefix == stock[:cursor] and event == alternatives[0]
            for alt in alternatives:
                assert any(a.kind == "BUILD_SETTLEMENT" and asdict(a) == alt[4] for a in view.legal_actions)
            return driver, focal, arena.sha(arena.encode(prefix))
        prefix.append(event)
        assert not tape.step(driver, view, move).terminated
    raise ValueError("The split was not found")


def run_future(driver, focal, first, seed):
    driver, focal = deepcopy((driver, focal))
    tape = arena.ChanceTape(seed, driver, reuse_observations=True)
    deck = arena.sha(arena.encode(driver.env.game.state.development_listdeck))
    seat = driver.learner
    turn = driver.view.context.turn_number
    acquired = []
    open_sites = []
    for step in range(5000):
        if step:
            before = driver.view
            driver.maybe_offer(focal_policy=focal)
            if driver.view.context.version != before.context.version:
                offer = driver.view.context.offer
                assert arena.validate_trade_offer(offer, before, before.context)
        view = driver.view
        if not step:
            move = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == first)
        elif view.player_id == seat:
            move = focal.act(view)
            if move.kind == "BUILD_SETTLEMENT" and view.context.turn_number <= turn + 8 and move.target in open_sites:
                acquired.append([view.context.turn_number, move.target])
        else:
            move = driver.opponent_action()
        assert any(a is move for a in view.legal_actions)
        result = tape.step(driver, view, move)
        if not step:
            public = driver.env.observe(seat)
            open_sites = sorted(connected_settlement_sites(public.board, public.buildings, public.roads, seat))
        if result.terminated or result.truncated:
            points = [driver.env.observe(player).own_victory_points for player in range(4)]
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            return {"winner": result.winner, "points": points, "turn": view.context.turn_number,
                    "deck": deck, "rolls": tape.rolls, "sites": open_sites, "acquired": acquired}
    raise ValueError("Unresolved continuation")


def collect(row):
    driver, focal, prefix = find_root(row)
    targets = {arm: row["first_divergence"][n][4]["target"] for n, arm in enumerate(arena.ARMS)}
    futures = []
    for index in range(8):
        seed = arena._key(DOMAIN, row["board"], row["seat"], index)
        branches = {arm: run_future(driver, focal, targets[arm], seed) for arm in arena.ARMS}
        a, b = (branches[arm] for arm in arena.ARMS)
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        futures.append({"seed": seed, **branches})
    return {"board": row["board"], "seat": row["seat"], "field": row["field"],
            "turn": driver.view.context.turn_number, "targets": targets,
            "shared_prefix_sha256": prefix, "futures": futures}


def summarize(rows):
    original = parent_rows()
    roots = []
    for row, previous in zip(rows, original, strict=True):
        assert row["board"] == previous["board"] and row["seat"] == previous["seat"]
        assert row["turn"] == previous["first_divergence"][0][1] and len(row["futures"]) == 8
        counts = {}
        a_only = b_only = 0
        for arm in arena.ARMS:
            counts[arm] = {"wins": 0, "early_extra_site": 0, "only_this_arm_left_site_open": 0}
        for n, future in enumerate(row["futures"]):
            assert future["seed"] == arena._key(DOMAIN, row["board"], row["seat"], n)
            a, b = (future[arm] for arm in arena.ARMS)
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            a_won, b_won = (g["winner"] == row["seat"] for g in (a, b))
            a_only += a_won and not b_won
            b_only += b_won and not a_won
            for arm, other in (("stock", "challenger"), ("challenger", "stock")):
                g = future[arm]
                assert g["points"][g["winner"]] >= 10
                assert all(row["turn"] <= t <= row["turn"] + 8 and site in g["sites"] for t, site in g["acquired"])
                counts[arm]["wins"] += g["winner"] == row["seat"]
                counts[arm]["early_extra_site"] += bool(g["acquired"])
                counts[arm]["only_this_arm_left_site_open"] += any(
                    site not in future[other]["sites"] for _, site in g["acquired"]
                )
        initial_win = {arm: previous[arm]["winner"] == row["seat"] for arm in arena.ARMS}
        roots.append({"board": row["board"], "targets": row["targets"], "original_win": initial_win,
                      "futures": 8, **counts, "gained": b_only, "lost": a_only})
    return {"roots": roots, "all": {
        arm: {metric: sum(root[arm][metric] for root in roots) for metric in roots[0][arm]}
        for arm in arena.ARMS
    }, "gained": sum(r["gained"] for r in roots), "lost": sum(r["lost"] for r in roots)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("run", "score"))
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    journal = HERE / "futures.jsonl.gz"
    if args.phase == "run":
        assert arena.source_identity() == json.loads((HERE.parent / "freeze.json").read_text())["sources"]
        with arena._single_thread_environment(), ProcessPoolExecutor(args.workers, initializer=arena._configure_worker) as pool:
            rows = list(pool.map(collect, parent_rows()))
        journal.write_bytes(gzip.compress(b"".join(arena.encode(r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    report = {"engine": arena.verify_engine_installation(), "journal_sha256": arena.sha(raw),
              "protocol_sha256": arena.sha((HERE / "PROTOCOL.md").read_bytes()),
              "script_sha256": arena.sha(Path(__file__).read_bytes()), "parent_journal_sha256": SOURCE,
              **summarize(list(map(json.loads, raw.splitlines())))}
    if args.phase == "run":
        arena.dump(HERE / "summary.json", report)
    else:
        assert report == json.loads((HERE / "summary.json").read_bytes())
    print(json.dumps(report))


if __name__ == "__main__":
    main()
