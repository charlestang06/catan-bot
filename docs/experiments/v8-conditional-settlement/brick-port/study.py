"""Trace the historical brick port and replay both directions on its exact draft."""

import argparse
import gzip
import hashlib
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import cache
from pathlib import Path

from colonist_rl.board import BoardSpec, Port
from colonist_rl.contracts import RESOURCES, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from colonist_rl.trades import validate_trade_offer
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
DATA = STUDIES / "tournament-replays-2026-12-02/data"
GAME = "-NplKRxD_JeajiKo7I-h"
DOMAIN = 996173
TAPES = 32
ROADS = {"harbor": (2, 12), "inland": (1, 9)}  # Doubled edge midpoints, in archive coordinates.
BUY = ("BUY_DEVELOPMENT_CARD", "BUILD_SETTLEMENT", "BUILD_ROAD", "BUILD_CITY")
implant = runpy.run_path(str(STUDIES / "competitive-opening-2026-12-02/replay-fork/replay.py"))[
    "implant"
]
CardFirstPlanner = runpy.run_path(
    str(STUDIES / "v8-expansion-choice/card-forks/full-games/candidate.py")
)["CardFirstPlanner"]


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@cache
def source():
    def get(name):
        with gzip.open(DATA / name, "rt") as reader:
            records = [r for r in map(json.loads, reader) if r.get("id") == GAME]
        (row,) = records
        return row

    return get("champs-s35-d1.jsonl.gz"), get("champs-s35-d1-openings.jsonl.gz")["opening"]["picks"]


def reconstruct(opening):
    game, picks = source()
    driver = new_match(DOMAIN, 0, "heuristics")
    faces = {(x, y): (res.upper(), number) for x, y, res, number in game["board"]["tiles"]}
    coords = [(t.q, t.r) for t in driver.view.board.tiles]
    land = [faces[2 * q + r, 3 * r] for q, r in coords]
    board = BoardSpec.from_hexes(coords, [v[0] for v in land], [v[1] for v in land])
    ports = [
        Port(
            tuple(board.vertices.index(tuple(v)) for v in (a, b)),
            None if res == "generic" else res.upper(),
            3 if res == "generic" else 2,
        )
        for res, a, b in game["board"]["ports"]
    ]
    board = replace(board, ports=tuple(ports))
    implant(driver.env, board)
    edge_at = {
        tuple(x + y for x, y in zip(board.vertices[a], board.vertices[b], strict=True)): index
        for index, (a, b) in enumerate(board.edges)
    }
    assert len(edge_at) == 72 and tuple(picks[0]["road"]) == ROADS["harbor"]
    for i, pick in enumerate(picks):
        seat = pick["seat"] - 1
        vertex = board.vertices.index(tuple(pick["vertex"]))
        edge = edge_at[ROADS[opening] if i == 0 else tuple(pick["road"])]
        for kind, target in (("BUILD_SETTLEMENT", vertex), ("BUILD_ROAD", edge)):
            v = driver.view
            assert v.player_id == seat and v.context.kind == kind.replace(
                "BUILD_", "BUILD_INITIAL_"
            )
            action = next(a for a in v.legal_actions if a.kind == kind and a.target == target)
            driver.step(action)
    view = driver.view
    assert len(view.buildings) == len(view.roads) == 8 and view.player_id == 0
    assert not connected_settlement_sites(board, view.buildings, view.roads, 0)
    target = board.vertices.index((0, 8))
    (brick_port,) = [p for p in board.ports if p.resource == "BRICK"]
    excluded = settlement_exclusion(board, view.buildings)
    assert set(brick_port.vertices) - excluded == {target}
    owned_roads = []
    for edge in connectable_road_edges(board, view.buildings, view.roads, 0):
        after = (*view.roads, Road(edge, 0))
        if target in connected_settlement_sites(board, view.buildings, after, 0):
            owned_roads.append(edge)
    assert len(owned_roads) == (1 if opening == "harbor" else 0)
    for seat in range(1, 4):
        driver.policies[seat] = PlannerPolicy()
    return (
        driver,
        target,
        {
            "native_edge": edge_at[ROADS[opening]],
            "target": target,
            "other_brick_endpoint": next(v for v in brick_port.vertices if v != target),
            "one_road_to_brick_port": owned_roads,
            "setup_hands": [list(driver.env.observe(i).hand) for i in range(4)],
        },
    )


def historical():
    game, _ = source()
    events = game["events"]
    start = next(i for i, e in enumerate(events) if e[0] == "roll")
    purchases = [
        (i, e[2] if e[0] == "build" else "card")
        for i, e in enumerate(events)
        if i >= start and e[0] in ("build", "buy_dev") and e[1] == 1
    ]
    discounts = [
        (i, e)
        for i, e in enumerate(events)
        if e[:3] == ["trade", 1, "bank"] and e[3] == ["brick", "brick"] and len(e[4]) == 1
    ]
    assert [p for p in purchases if p[0] < discounts[0][0]] == [
        (69, "card"),
        (89, "road"),
        (116, "settlement"),
        (139, "road"),
    ]
    return {
        "game": GAME,
        "winning_seat": game["winner"],
        "scores_by_seat": game["scoresBySeat"],
        "purchases": purchases,
        "single_2_for_1_brick_exchanges": discounts,
    }


def opening_choices():
    reference, target, _ = reconstruct("harbor")
    board = reference.view.board
    home = board.vertices.index((1, 5))
    decisions = {}
    for name, actor in (
        ("v6_opening", PlannerPolicy(destination_planning=False)),
        ("v8", PlannerPolicy()),
    ):
        driver = new_match(DOMAIN, 0, "heuristics")
        implant(driver.env, board)
        recommended_home = actor.act(driver.view)
        assert recommended_home.kind == "BUILD_SETTLEMENT"
        driver.step(next(a for a in driver.view.legal_actions if a.target == home))
        move = actor.act(driver.view)
        assert move.kind == "BUILD_ROAD" and any(move is a for a in driver.view.legal_actions)
        decisions[name] = {
            "unforced_home": recommended_home.target,
            "forced_home": home,
            "opening_edge": move.target,
        }
        if name == "v8":
            assert actor.destination_plan.target == target
            decisions[name]["nominated_site"] = target
    assert [d["opening_edge"] for d in decisions.values()] == [13, 41]
    return decisions


def game(index, opening, card_first):
    driver, target, setup = reconstruct(opening)
    actor = CardFirstPlanner() if card_first else PlannerPolicy()
    tape = ChanceTape(_key(DOMAIN, index), driver, reuse_observations=True)
    deck = hashlib.sha256(packed(driver.env.game.state.development_listdeck)).hexdigest()
    bought = []
    trades = 0
    for _ in range(5000):
        before = driver.view
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.context.version != before.context.version:
            assert validate_trade_offer(view.context.offer, before, before.context)
        move = actor.act(view) if view.player_id == 0 else driver.opponent_action()
        assert any(move is a for a in view.legal_actions)
        if view.player_id == 0:
            if move.kind in BUY:
                bought.append([view.context.turn_number, move.kind, move.target])
            if move.kind == "MARITIME_TRADE" and move.give[RESOURCES.index("BRICK")] == 2:
                assert sum(move.give) == 2 and sum(move.receive) == 1
                assert any(b.owner == 0 and b.vertex == target for b in view.buildings)
                trades += 1
        outcome = tape.step(driver, view, move)
        if outcome.terminated or outcome.truncated:
            points = [driver.env.observe(s).own_victory_points for s in range(4)]
            assert (
                outcome.terminated
                and not outcome.truncated
                and points == list(driver.env._actual_vp())
            )
            assert points[outcome.winner] >= 10
            return {
                "purchases": bought,
                "wins": int(outcome.winner == 0),
                "winner": outcome.winner,
                "points": points,
                "deck": deck,
                "rolls": tape.rolls,
                "setup": setup,
                "brick_settled": any(k == "BUILD_SETTLEMENT" and v == target for _, k, v in bought),
                "exchanges": trades,
                "intervention": actor.decisions if card_first else [],
            }
    raise RuntimeError("unresolved game")


def quartet(index):
    records = {
        direction: {arm: game(index, direction, arm == "card") for arm in ("stock", "card")}
        for direction in ROADS
    }
    return {"index": index, "games": records}


def summarize(rows):
    assert [r["index"] for r in rows] == list(range(TAPES))
    result = {}
    for r in rows:
        games = [g for pair in r["games"].values() for g in pair.values()]
        longest = max(games, key=lambda g: len(g["rolls"]))
        for g in games:
            assert (
                g["rolls"] == longest["rolls"][: len(g["rolls"])] and g["deck"] == longest["deck"]
            )
            assert g["setup"]["setup_hands"] == longest["setup"]["setup_hands"]
        for pair in r["games"].values():
            if not pair["card"]["intervention"]:
                assert pair["card"] == pair["stock"]
    for direction in ROADS:
        result[direction] = {}
        for arm in ("stock", "card"):
            games = [r["games"][direction][arm] for r in rows]
            result[direction][arm] = {
                "wins": sum(g["wins"] for g in games),
                "brick_settled": sum(g["brick_settled"] for g in games),
                "games_using_brick_2_to_1": sum(bool(g["exchanges"]) for g in games),
                "brick_2_to_1_exchanges": sum(g["exchanges"] for g in games),
                "card_interventions": sum(bool(g["intervention"]) for g in games),
            }
    return {"tapes": len(rows), "historical": historical(), "outcomes": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("play", "score", "replay", "opening"))
    args = parser.parse_args()
    if args.mode == "opening":
        print(json.dumps(opening_choices()))
        raise SystemExit(0)
    path = HERE / "games.jsonl.gz"
    if args.mode == "play":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(quartet, range(TAPES)))
        raw = b"".join(packed(r) + b"\n" for r in rows)
        path.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(path.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
    summary = summarize(rows)
    summary["journal_sha256"] = hashlib.sha256(raw).hexdigest()
    summary = json.loads(packed(summary))
    if args.mode == "play":
        (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    else:
        assert summary == json.loads((HERE / "summary.json").read_bytes())
        if args.mode == "replay":
            assert packed(quartet(0)) == packed(rows[0])
    print(json.dumps(summary["outcomes"]))
