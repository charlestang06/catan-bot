"""Replay the published D1 opening, ranking all legal sites on pip and board-share metrics."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import sys

from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import (
    Action, Building, DecisionContext, Observation, PublicPlayer, RESOURCES, Road, ZERO,
)
from colonist_rl.multi_plan_policy import MultiPlanPolicy
from colonist_rl.settlement_sites import settlement_exclusion


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from audit_brazil_final import audit_recipe, road_destinations

SEATS = [1, 2, 3, 4, 4, 3, 2, 1]
DIRECTIONS = {"N": (0,-2), "NE": (1,-1), "SE": (1,1),
              "S": (0,2), "SW": (-1,1), "NW": (-1,-1)}


def pips(number):
    return 6 - abs(7 - number) if number else 0


def resource_pips(tiles):
    return {
        resource: sum(pips(tile.number) for tile in tiles if tile.resource == resource)
        for resource in RESOURCES
    }


def board_from_rows(rows):
    if list(map(len, rows)) != [3, 4, 5, 4, 3]:
        raise ValueError("Expected the five rows of a standard board")
    standard = BoardSpec.standard()
    resources, numbers = zip(*(pair for row in rows for pair in row), strict=True)
    if Counter(resources) != Counter(tile.resource for tile in standard.tiles):
        raise ValueError("Nonstandard terrain counts")
    if Counter(numbers) != Counter(tile.number for tile in standard.tiles):
        raise ValueError("Nonstandard token counts")
    return BoardSpec.from_hexes([(t.q, t.r) for t in standard.tiles], resources, numbers)


def add_ports(board, entries):
    ports = []
    for entry in entries:
        vertices = tuple(board.vertices.index(tuple(xy)) for xy in entry["vertices"])
        edge = board.edges.index(tuple(sorted(vertices)))
        if sum(edge in local_edges for local_edges in board.tile_edges) != 1:
            raise ValueError("Port endpoints must identify a coastal edge")
        resource = entry["resource"]
        ports.append(Port(vertices, resource, 2 if resource else 3))
    if len({v for port in ports for v in port.vertices}) != 18:
        raise ValueError("Expected 18 distinct harbor endpoints")
    if Counter(p.resource for p in ports) != Counter({None: 4, **dict.fromkeys(RESOURCES, 1)}):
        raise ValueError("Expected the nine standard harbors")
    return replace(board, ports=tuple(ports))


def public_view(board, seat, turn, buildings, roads, grants, kind, legal):
    stage = "BUILD_INITIAL_SETTLEMENT" if kind == "BUILD_SETTLEMENT" else "BUILD_INITIAL_ROAD"
    players = []
    for player in range(4):
        settlements = sum(b.owner == player for b in buildings)
        owned = [set(board.edges[r.edge]) for r in roads if r.owner == player]
        enemies = {b.vertex for b in buildings if b.owner != player}
        longest = int(bool(owned)) + int(len(owned) == 2 and bool((owned[0] & owned[1]) - enemies))
        players.append(PublicPlayer(
            player, settlements, sum(grants[player]), 0, 15 - len(owned),
            5 - settlements, longest_road=longest,
        ))
    actor = seat - 1
    return Observation(
        player_id=actor, board=board, rules=RulesConfig.standard(),
        context=DecisionContext(
            stage, actor, actor, len(buildings) + len(roads), turn - int(turn >= 4),
            eligible_partners=tuple(p for p in range(4) if p != actor),
        ),
        players=tuple(players), hand=grants[actor], development=ZERO,
        buildings=tuple(sorted(buildings, key=lambda b: b.vertex)),
        roads=tuple(sorted(roads, key=lambda r: r.edge)),
        robber_tile=next(t.id for t in board.tiles if t.resource == "DESERT"),
        legal_actions=tuple(sorted((Action(kind, v) for v in legal), key=repr)),
    )


def rank_info(scores, site, legal):
    score = scores[site]
    top_value = max(scores[v] for v in legal)
    return {
        "rank": 1 + sum(scores[v] > score for v in legal),
        "ties_including_pick": sum(scores[v] == score for v in legal),
        "best_vertices": [v for v in legal if scores[v] == top_value],
    }


def audit(fixture):
    board = add_ports(board_from_rows(fixture["rows"]), fixture["ports"])
    totals = resource_pips(board.tiles)
    sites, pip_scores, share_scores = [], [], []
    for vertex, xy in enumerate(board.vertices):
        tiles = [tile for tile, corners in zip(board.tiles, board.tile_vertices, strict=True)
                 if vertex in corners]
        production = resource_pips(tiles)
        shares = {r: Fraction(production[r], totals[r]) for r in RESOURCES}
        pip_scores.append(sum(production.values()))
        share_scores.append(sum(shares.values()))
        sites.append({
            "vertex": vertex, "xy": xy, "adjacent_tiles": [tile.id for tile in tiles],
            "faces": [[tile.resource, tile.number] for tile in tiles],
            "resource_pips": production, "total_pips": pip_scores[-1],
            "ports": [p.resource or "ANY" for p in board.ports if vertex in p.vertices],
            "share_by_resource": {r: str(value) for r, value in shares.items()},
            "sum_of_resource_shares": str(share_scores[-1]),
        })

    picks, buildings, players, firsts = [], [], {}, {}
    roads, grants = [], [ZERO] * 4
    for i, pick in enumerate(fixture["picks"]):
        seat, name = pick["seat"], pick["player"]
        if i >= len(SEATS) or pick["number"] != i + 1 or seat != SEATS[i]:
            raise ValueError(f"Invalid snake-draft prefix at pick {i+1}")
        if seat in players and players[seat] != name:
            raise ValueError(f"Conflicting player names for seat {seat}")
        players[seat] = name
        wanted = sorted(pick["adjacent_tiles"])
        matches = [
            site["vertex"] for site in sites if site["adjacent_tiles"] == wanted
            and ("vertex_xy" not in pick or list(site["xy"]) == pick["vertex_xy"])
        ]
        if len(matches) != 1:
            raise ValueError(f"Pick {i+1} needs an unambiguous vertex, matched {matches}")
        vertex, = matches
        excluded = settlement_exclusion(board, tuple(buildings))
        legal = [v for v in range(len(sites)) if v not in excluded]
        if vertex not in legal:
            raise ValueError(f"Illegal placement at pick {i+1}")
        site = sites[vertex]
        view = public_view(board, seat, i, buildings, roads, grants, "BUILD_SETTLEMENT", legal)
        record = {
            **pick, "vertex": vertex, "legal_count": len(legal),
            "legal_vertices": legal, "pips": site["total_pips"],
            "pip_rank": rank_info(pip_scores, vertex, legal),
            "board_share_rank": rank_info(share_scores, vertex, legal),
            "faces": site["faces"],
            "share_by_resource": site["share_by_resource"],
            "ports_at_site": site["ports"],
            "recipe": audit_recipe(view, vertex),
        }
        if seat in firsts:
            first = sites[firsts[seat]]
            pair = {r: first["resource_pips"][r] + site["resource_pips"][r] for r in RESOURCES}
            record["pair_pips_by_resource"] = pair
            record["pair_total_pips"] = sum(pair.values())
            record["starting_cards"] = dict(Counter(
                resource for resource, token in site["faces"] if token
            ))
            grants[seat-1] = tuple(record["starting_cards"].get(r, 0) for r in RESOURCES)
            record["ports_at_pair"] = sorted(set(first["ports"] + site["ports"]))
            record["cards_if_order_reversed"] = dict(Counter(
                resource for resource, token in first["faces"] if token
            ))
        else:
            firsts[seat] = vertex
        xy = board.vertices[vertex]
        dx, dy = DIRECTIONS[pick["road"]]
        other = board.vertices.index((xy[0] + dx, xy[1] + dy))
        edge = board.edges.index(tuple(sorted((vertex, other))))
        doubled_midpoint = [a + b for a, b in zip(xy, board.vertices[other], strict=True)]
        if doubled_midpoint != pick["road_doubled_midpoint"]:
            raise ValueError(f"Road label mismatch at pick {i+1}")
        taken = {r.edge for r in roads}
        legal_roads = [e for e, pair in enumerate(board.edges) if vertex in pair and e not in taken]
        if edge not in legal_roads:
            raise ValueError(f"Illegal road at pick {i+1}")
        record["road_destinations_by_edge"] = {
            str(e): road_destinations(view, vertex, e) for e in legal_roads
        }
        buildings.append(Building(vertex, seat - 1))
        road_view = public_view(board, seat, i, buildings, roads, grants, "BUILD_ROAD", legal_roads)
        record["road_edge"] = edge
        record["legal_road_edges"] = legal_roads
        record["raw_recommended_road"] = MultiPlanPolicy().act(road_view).target
        roads.append(Road(edge, seat - 1))
        picks.append(record)

    if len(picks) == len(SEATS):
        final_blocked = settlement_exclusion(board, tuple(buildings))
        final_edges = {r.edge for r in roads}
        for record in picks:
            via = next(v for v in board.edges[record["road_edge"]] if v != record["vertex"])
            routes = record["road_destinations_by_edge"][str(record["road_edge"])]
            for destination in routes:
                target = destination["vertex"]
                extra_edge = board.edges.index(tuple(sorted((via, target))))
                destination["free_after_setup"] = target not in final_blocked and extra_edge not in final_edges

    return {
        "source": fixture["source"], "map_source": fixture["map_source"], "event": fixture["event"],
        "board_pips": totals, "sites": sites, "picks": picks,
        "rank_definition": "1 + count of legal sites with a strictly higher score",
        "share_definition": "For each resource, incident tile pips / all board tile pips of that resource. The scalar score sums those five fractions with equal weight.",
        "summary": {
            "settlement_picks": len(picks),
            "matched_recipe": sum(p["vertex"] == p["recipe"]["recipe_choice_vertex"] for p in picks),
            "in_four_site_shortlist": sum(bool(p["recipe"]["expert_shortlist_slots"]) for p in picks),
            "matched_top_pip_including_ties": sum(p["pip_rank"]["rank"] == 1 for p in picks),
            "matched_top_board_share_including_ties": sum(p["board_share_rank"]["rank"] == 1 for p in picks),
            "matched_raw_road": sum(p["road_edge"] == p["raw_recommended_road"] for p in picks),
        },
    }


if __name__ == "__main__":
    result = audit(json.loads((HERE / "replay.json").read_text()))
    (HERE / "result.json").write_text(json.dumps(result, indent=2) + "\n")
