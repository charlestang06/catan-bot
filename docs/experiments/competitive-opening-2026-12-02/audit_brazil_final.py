"""Geometry, legal-menu and recipe checks for Felipe Maranha's published 2024 final.

From the project root use PYTHONPATH=src .venv/bin/python /path/to/audit_brazil_final.py.
The artifact contains one audit per distinct observable placement geometry.
"""

from collections import Counter
from dataclasses import replace
from itertools import product
import json
from pathlib import Path

from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import (
    Action, Building, DecisionContext, Observation, PublicPlayer, RESOURCES, Road, ZERO,
)
from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement
from colonist_rl.planner.opening_position_value import opening_slate
from colonist_rl.settlement_sites import settlement_exclusion

HERE = Path(__file__).resolve().parent
CASE = json.loads((HERE / "brazil-2024-final.json").read_text())


def board_and_sites():
    faces = [pair for row in CASE["rows"] for pair in row]
    coordinates = [(t.q, t.r) for t in BoardSpec.standard().tiles]
    board = BoardSpec.from_hexes(coordinates, *zip(*faces))
    def vertex(xy):
        return board.vertices.index(tuple(xy))
    def edge(a, b):
        return board.edges.index(tuple(sorted((a, b))))
    ports = []
    for source in CASE["ports"]:
        vertices = tuple(map(vertex, source["vertices"]))
        edge_id = edge(*vertices)
        assert sum(edge_id in row for row in board.tile_edges) == 1
        ports.append(Port(vertices, source["resource"], 2 if source["resource"] else 3))
    board = replace(board, ports=tuple(ports))
    sites = []
    for player in CASE["players"]:
        pair = []
        for source in player["sites"]:
            site = vertex(source["vertex"])
            road = edge(site, vertex(source["road_to"]))
            pair.append((site, road))
        sites.append(pair)
    assert (len(board.tiles), len(board.vertices), len(board.edges), len(board.ports)) == (19, 54, 72, 9)
    assert Counter(t.resource for t in board.tiles) == Counter(t.resource for t in BoardSpec.standard().tiles)
    assert Counter(t.number for t in board.tiles) == Counter(t.number for t in BoardSpec.standard().tiles)
    assert len({v for port in ports for v in port.vertices}) == 18
    assert Counter(p.resource for p in ports) == Counter({None: 4, **dict.fromkeys(RESOURCES, 1)})
    assert len({r for pair in sites for _, r in pair}) == 8
    return board, sites


def features(board, site):
    adjacent = [tile for tile, vertices in zip(board.tiles, board.tile_vertices) if site in vertices]
    numbered = [tile for tile in adjacent if tile.number]
    grant = tuple(sum(t.resource == r for t in numbered) for r in RESOURCES)
    numbers = sorted(t.number for t in numbered)
    return numbers, grant, sum(6 - abs(n - 7) for n in numbers)


def legal_sites(board, buildings):
    blocked = settlement_exclusion(board, tuple(buildings))
    return [v for v in range(len(board.vertices)) if v not in blocked]


def road_destinations(view, origin, edge):
    board = view.board
    via = next(v for v in board.edges[edge] if v != origin)
    blocked = settlement_exclusion(board, view.buildings + (Building(origin, view.player_id),))
    occupied_edges = {r.edge for r in view.roads}
    destinations = []
    for next_edge, endpoints in enumerate(board.edges):
        if next_edge == edge or next_edge in occupied_edges or via not in endpoints:
            continue
        target = next(v for v in endpoints if v != via)
        if target in blocked:
            continue
        destinations.append({
            "vertex": target, "numbers": features(board, target)[0],
            "ports": [{"resource": p.resource, "ratio": p.ratio}
                      for p in board.ports if target in p.vertices],
        })
    return destinations


def audit_recipe(view, expert):
    legal = view.legal_actions
    raw = MultiPlanPolicy().act(view)
    recipe = recipe_placement(view, raw)
    shortlist = [c.action.target for c in opening_slate(view, raw)]
    expert_slots = [label for label, vertex in zip(
        ("raw", "pip", "recipe", "frontier"), shortlist, strict=True,
    ) if vertex == expert]
    # Passing each action as incumbent makes opening_slate expose its exact
    # score. This ranks the full legal menu even though the ordinary slate is small.
    scores = {a.target: opening_slate(view, a)[0].recipe_score for a in legal}
    assert scores[recipe.target] == max(scores.values())
    pips = {a.target: features(view.board, a.target)[2] for a in legal}
    def rank(values, vertex):
        return 1 + sum(score > values[vertex] for score in values.values())
    return {
        "recipe_top_vertices": [v for v, s in scores.items() if s == max(scores.values())],
        "recipe_choice_vertex": recipe.target,
        "recipe_chosen_pips": pips[recipe.target],
        "recipe_chosen_numbers": features(view.board, recipe.target)[0],
        "recipe_chosen_resource_numbers": [
            [t.resource, t.number] for t, vertices in zip(view.board.tiles, view.board.tile_vertices)
            if recipe.target in vertices and t.number
        ],
        "raw_choice_vertex": raw.target,
        "shortlist_vertices_raw_pip_recipe_frontier": shortlist,
        "expert_shortlist_slots": expert_slots,
        "expert_vertex_recipe_rank": rank(scores, expert),
        "expert_vertex_recipe_score": scores[expert],
        "top_recipe_score": scores[recipe.target],
        "expert_vertex_pips_rank_allow_ties": rank(pips, expert),
        "expert_vertex_pips": pips[expert],
        "highest_legal_pips": max(pips.values()),
    }


def audit():
    board, sites = board_and_sites()
    completed_buildings = [Building(site, owner) for owner, pair in enumerate(sites)
                           for site, _ in pair]
    # Orange, blue and white have unknown first/second ordering. Replay every
    # compatible history and only collapse views when the fields used agree.
    roots = {}
    for flips in product([0, 1], repeat=3):
        first = (flips[0], 0, flips[1], flips[2])
        seats = (0, 1, 2, 3, 3, 2, 1, 0)
        buildings, roads, grants = [], [], [ZERO] * 4
        for turn, seat in enumerate(seats):
            is_return = turn >= 4
            site, road = sites[seat][(1 - first[seat]) if is_return else first[seat]]
            legal = legal_sites(board, buildings)
            assert site in legal
            available_roads = [i for i, e in enumerate(board.edges)
                               if site in e and all(r.edge != i for r in roads)]
            assert road in available_roads
            if seat == 1:
                key = (sites[0][first[0]][0], is_return)
                players = []
                for player in range(4):
                    settlements = sum(b.owner == player for b in buildings)
                    players.append(PublicPlayer(player, settlements, sum(grants[player]), 0,
                                                roads_left=15-settlements, settlements_left=5-settlements))
                view = Observation(
                    player_id=seat, board=board, rules=RulesConfig.standard(),
                    context=DecisionContext("BUILD_INITIAL_SETTLEMENT", seat, seat, turn*2),
                    players=tuple(players), hand=grants[seat], development=ZERO,
                    buildings=tuple(buildings), roads=tuple(roads),
                    robber_tile=next(t.id for t in board.tiles if t.resource == "DESERT"),
                    legal_actions=tuple(Action("BUILD_SETTLEMENT", v) for v in legal),
                )
                if key not in roots:
                    destinations = {str(edge): road_destinations(view, site, edge)
                                    for edge in available_roads}
                    # Post-draft labels stay outside all inputs to the recipe.
                    for choices in destinations.values():
                        for option in choices:
                            target = option["vertex"]
                            option["excluded_after_actual_setup_by"] = [
                                {"seat": b.owner + 1, "vertex": b.vertex} for b in completed_buildings
                                if target in settlement_exclusion(board, (b,))
                            ]
                    roots[key] = {
                        "caio_first_vertex": key[0], "felipe_settlement_number": 1 + int(is_return),
                        "board_setup_pick_number": turn+1,
                        "occupied_vertices_before_pick": sorted(b.vertex for b in buildings),
                        "legal_settlement_vertices": legal, "chosen_vertex": site,
                        "legal_following_road_edges": available_roads, "chosen_road_edge": road,
                        "follow_on_settlement_destinations": destinations,
                        "adjacent_numbers": features(board, site)[0],
                        "recipe_full_legal_menu": audit_recipe(view, site),
                        "intended_return_candidates": [
                            {"numbers": nums, "matching_board_vertices": [v for v in range(54)
                             if features(board, v)[0] == sorted(nums)],
                             "matching_legal_vertices": [v for v in legal if features(board,v)[0] == sorted(nums)]}
                            for nums in CASE["wanted_returns"]
                        ],
                    }
                row = roots[key]
                assert row["legal_settlement_vertices"] == legal
                assert row["occupied_vertices_before_pick"] == sorted(b.vertex for b in buildings)
                assert row["legal_following_road_edges"] == available_roads
                raw = MultiPlanPolicy().act(view)
                assert row["recipe_full_legal_menu"]["recipe_choice_vertex"] == recipe_placement(view, raw).target
                assert row["recipe_full_legal_menu"]["shortlist_vertices_raw_pip_recipe_frontier"] == [
                    c.action.target for c in opening_slate(view, raw)
                ]
            buildings.append(Building(site, seat))
            roads.append(Road(road, seat))
            if is_return:
                grants[seat] = features(board, site)[1]
    assert len(roots) == 4
    follow_on = CASE["observed_follow_on"]
    extension = tuple(board.vertices.index(tuple(xy)) for xy in follow_on["extension_road_xy"])
    extension_edge = board.edges.index(tuple(sorted(extension)))
    eventual = board.vertices.index(tuple(follow_on["eventual_settlement_xy"]))
    for (_, is_return), row in roots.items():
        if is_return:
            continue
        assert extension[0] in board.edges[row["chosen_road_edge"]]
        saw = next(d for d in row["follow_on_settlement_destinations"][str(row["chosen_road_edge"])]
                   if d["vertex"] == eventual)
        assert saw["numbers"] == [9] and saw["ports"] == [{"resource": None, "ratio": 3}]
        assert not saw["excluded_after_actual_setup_by"]
        row["observed_later_road_and_settlement"] = {"road_edge": extension_edge, "settlement": eventual}
    return {
        "case_id": CASE["case_id"], "observed_games": 1, "compatible_full_settlement_sequences": 8,
        "conditions": "Each of two possible initial Caio sites yields a first and a return decision. The alternatives are dependent sensitivity cases on one board.",
        "rank_method": "One plus the number of legal sites with strictly higher score. The recipe baseline gets only public information available at each assumed prefix.",
        "coordinate_system": "Vertex IDs are indices in BoardSpec.from_hexes using row-major axial coordinates. Each edge ID maps to its two vertex IDs.",
        "vertex_xy_by_id": board.vertices, "edge_vertices_by_id": board.edges,
        "player_sites_and_roads": [{"seat": i + 1, "site_and_road_ids": pair,
                                    "ordered": CASE["players"][i]["ordered"]}
                                   for i, pair in enumerate(sites)],
        "conditional_roots": list(roots.values()),
    }


if __name__ == "__main__":
    output = audit()
    (HERE / "brazil-2024-final-audit.json").write_text(json.dumps(output, indent=2) + "\n")
    for row in output["conditional_roots"]:
        print(row["caio_first_vertex"], row["felipe_settlement_number"], len(row["legal_settlement_vertices"]),
              row["chosen_vertex"], row["recipe_full_legal_menu"], row["intended_return_candidates"])
