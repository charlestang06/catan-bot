"""Replay stored public positions over the JSettlers robot's Python stdio protocol."""
from contextlib import redirect_stdout
from dataclasses import astuple
import gzip
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch

from colonist_rl.adapters import jsettlers
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "second-tournament-replay"))
from stac_board import NODES, edge_nodes

RESOURCE = {"BRICK": 1, "ORE": 2, "SHEEP": 3, "WHEAT": 4, "WOOD": 5, "DESERT": 6}


def packet(view, first, allow_offer):
    # Native seat numbers may rotate relative to the first player's zero-based seat.
    seat = lambda p: (p + first) % 4
    board = view.board
    hexes = {t.id: ((7 + 2 * (t.q + t.r)) << 4) + 7 + 2 * t.q for t in board.tiles}
    nodes = {}
    for t in board.tiles:
        for vertex, offset in zip(board.tile_vertices[t.id], NODES, strict=True):
            native = hexes[t.id] + offset
            assert nodes.setdefault(vertex, native) == native
    lookup = {tuple(sorted(edge_nodes(n))): n for n in range(256)}
    edges = {i: lookup[tuple(sorted((nodes[a], nodes[b])))] for i, (a, b) in enumerate(board.edges)}
    tiles = [
        [hexes[t.id], RESOURCE[t.resource], t.number, [nodes[n] for n in board.tile_vertices[t.id]],
         [edges[e] for e in board.tile_edges[t.id]]] for t in board.tiles
    ]
    ports = [[lookup[tuple(sorted(nodes[n] for n in port.vertices))], RESOURCE.get(port.resource, 0)]
             for port in board.ports]
    targets = {"BUILD_ROAD": edges, "BUILD_CITY": nodes, "BUILD_SETTLEMENT": nodes, "MOVE_ROBBER": hexes}
    menu = [
        [a.kind, targets[a.kind][a.target] if a.target is not None else None,
         seat(a.partner) if a.partner is not None else None, RESOURCE.get(a.resource),
         RESOURCE.get(a.second_resource), a.give if any(a.give) else None, a.receive if any(a.receive) else None]
        for a in view.legal_actions
    ]
    # The robot sees each opponent's known cards plus an unknown count. Preserve
    # public lower bounds and let the real worker calculate the remaining means.
    known = {b.player_id: b.lower for b in view.beliefs}
    players = [
        [seat(p.player_id), *astuple(p)[1:], view.hand if p.player_id == view.player_id else known[p.player_id]]
        for p in view.players
    ]
    c = view.context
    assert c.offer is None
    events = [[e.sequence, e.kind, seat(e.actor)] for e in view.events
              if e.actor is not None and e.kind in ("PLAY_YEAR_OF_PLENTY", "PLAY_ROAD_BUILDING", "PLAY_MONOPOLY")]
    return [[tiles, ports], seat(view.player_id), first, view.rules.victory_points, c.kind, c.version,
            c.turn_number, seat(c.turn_owner), c.has_rolled, c.has_played_development_card,
            c.discard_remaining, c.free_roads, None, players, view.hand, view.development,
            [[nodes[b.vertex], seat(b.owner), b.level] for b in view.buildings],
            [[edges[r.edge], seat(r.owner)] for r in view.roads], hexes[view.robber_tile],
            menu, allow_offer, events]


def reply(request, policy):
    out = io.StringIO()
    with patch.object(jsettlers, "PlannerPolicy", policy), patch.object(
        sys, "stdin", io.StringIO(json.dumps(request) + "\n")
    ), redirect_stdout(out):
        jsettlers.main()
    fields = [int(n) for n in out.getvalue().strip().split()]
    if fields[0] == -1:
        assert len(fields) == 12 and request[-2]
    else:
        assert len(fields) == 1 and 0 <= fields[0] < len(request[-3])
    return fields


def replay(view, first, allow_offer):
    request = packet(view, first, allow_offer)
    result = {name: reply(request, cls) for name, cls in
              (("protected", PlannerPolicy), ("learned", LearnedTradePlanner))}
    result["menu"] = [a.kind for a in view.legal_actions]
    result["first_native_seat"] = first
    return result


def main():
    data = ROOT / "datasets/stac-decisions-v1/development/decisions.jsonl.gz"
    key = "s2-league5-game1:ordinary:25"
    with gzip.open(data, "rt") as stream:
        entry = next(r for r in map(json.loads, stream) if r["id"] == key)
    view = view_from_dict(entry["observation"])
    historical = {}
    for first in (0, 2):
        r = replay(view, first, True)
        assert r["protected"] == [0] and r["menu"][0] == "END_TURN"
        assert r["learned"] == [-1, (1 + first) % 4, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]
        historical[str(first)] = r
    closed = replay(view, 0, False)
    assert closed["learned"] == closed["protected"] == [0]
    guards = {}
    for case in ("winning", "nonwinning"):
        path = HERE.parent / "finish-protected-pricing" / f"{case}-root.json"
        view = view_from_dict(json.loads(path.read_bytes()))
        r = replay(view, 0, True)
        assert r["protected"] == r["learned"] and (r["learned"][0] == -1) == (case == "nonwinning")
        guards[case] = r
    result = {
        "historical_view": key,
        "method": "Public views encoded in PlannerView.request format and passed through the Python stdio worker. Java client/server networking was outside this check.",
        "open_window": historical, "closed_window": closed, "finish_and_priced_offer": guards,
    }
    (HERE / "package-adapter.json").write_text(json.dumps(result, indent=2) + "\n")
    print(key, historical["0"]["learned"], guards["winning"]["menu"][guards["winning"]["learned"][0]])


if __name__ == "__main__":
    main()
