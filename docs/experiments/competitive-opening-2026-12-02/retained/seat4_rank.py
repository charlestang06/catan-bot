"""Rank seat-four setup orders by production and early build access."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.opening_position_value import _PIPS, _pair_quality, setup_stage
from colonist_rl.settlement_sites import settlement_exclusion
from colonist_rl.successor_features import _second_setup_grant

_RESOURCE = {name: index for index, name in enumerate(RESOURCES)}
_ROAD = np.array(PUBLIC_BUILD_COSTS["BUILD_ROAD"])
_EXPANSION = _ROAD + np.array(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])
_COSTS = np.array(
    (_ROAD, PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"], PUBLIC_BUILD_COSTS["BUILD_CITY"], _EXPANSION)
)
_CHECKPOINTS = np.array([4, 8, 12, 16])
_EARLY_WEIGHTS = np.array([0.52, 0.28, 0.14, 0.06])
_DICE = np.random.default_rng(198725227).integers(1, 7, (2, 256, 16)).sum(axis=0)


def legal_pairs(view):
    """Enumerate orders from seat four's exact live menu and the distance rule."""
    if setup_stage(view) != 1 or view.player_id != 3 or len(view.buildings) != 3:
        raise ValueError("expected the first setup settlement of seat four")
    if any(action.kind != "BUILD_SETTLEMENT" or action.target is None for action in view.legal_actions):
        raise ValueError("expected only settlement actions")
    neighbors = [set() for _ in view.board.vertices]
    for a, b in view.board.edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    live = [action.target for action in view.legal_actions]
    return tuple(
        (first, second)
        for first in live
        for second in live
        if second != first and second not in neighbors[first]
    )


def _geometry(view, road_edges):
    board = view.board
    blocked = settlement_exclusion(board, view.buildings)
    opponents = {b.vertex for b in view.buildings}
    roads = {r.edge for r in view.roads}
    neighbors = [set() for _ in board.vertices]
    open_edges = [[] for _ in board.vertices]
    for edge, (a, b) in enumerate(board.edges):
        neighbors[a].add(b)
        neighbors[b].add(a)
        if edge not in roads:
            open_edges[a].append((edge, b))
            open_edges[b].append((edge, a))

    frontier = []
    for site, edges in enumerate(open_edges):
        locked = road_edges.get(site) if road_edges is not None else None
        if locked is not None and all(edge != locked for edge, _ in edges):
            raise ValueError("fixed free road must be vacant and adjacent to its setup site")
        frontier.append({
            target for edge, middle in edges
            if (locked is None or edge == locked) and middle not in opponents
            for extension, target in open_edges[middle]
            if extension != edge and target not in blocked and target not in neighbors[site]
        })
    return neighbors, frontier


def _production(view):
    count = len(view.board.vertices)
    production = np.zeros((count, 13, len(RESOURCES)), dtype=np.int16)
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if tile.number:
            production[list(vertices), tile.number, _RESOURCE[tile.resource]] += 1
    ratios = np.full((count, len(RESOURCES)), 4)
    for port in view.board.ports:
        index = slice(None) if port.resource is None else _RESOURCE[port.resource]
        for vertex in port.vertices:
            ratios[vertex, index] = np.minimum(ratios[vertex, index], port.ratio)
    return production, ratios


def score_orders(view, pairs, *, road_edges=None):
    """Score until a strict build recipe is payable, before trading or spending.

    Without locked roads, expansion geometry estimates what an available setup
    road could reach. The engine still selects and checks both live road moves.
    """
    pairs = tuple(pairs)
    if not set(pairs) <= set(legal_pairs(view)):
        raise ValueError("every requested order must be legal under the current menu")
    if road_edges is not None and any(vertex not in road_edges for pair in pairs for vertex in pair):
        raise ValueError("every locked site must specify its setup road")
    if not pairs:
        return {}
    neighbors, frontier = _geometry(view, road_edges)
    production, ratios = _production(view)
    pips = np.einsum("vnr,n->vr", production, _PIPS)
    # First turn for seat four has seen three rival rolls and its own roll.
    production_tape = production[:, _DICE].cumsum(axis=2)[:, :, _CHECKPOINTS - 1, :]
    publicly_known_hand = replace(view, bank=None)
    grant = {
        second: _second_setup_grant(publicly_known_hand, second)
        for second in {second for _, second in pairs}
    }
    if any(cards is None for cards in grant.values()):
        raise ValueError("standard setup grants must be publicly known")

    result = {}
    for start in range(0, len(pairs), 96):
        orders = pairs[start:start + 96]
        first, second = np.asarray(orders).T
        available = [
            (frontier[a] | frontier[b]) - neighbors[a] - neighbors[b] - {a, b}
            for a, b in orders
        ]
        has_expansion = np.array([bool(sites) for sites in available])
        base_hand = np.asarray([grant[b] for b in second]) + view.hand
        hand = production_tape[first] + production_tape[second] + base_hand[:, None, None, :]
        affordable = np.all(hand[:, :, :, None, :] >= _COSTS, axis=-1)
        affordable[..., 0] &= has_expansion[:, None, None]
        affordable[..., 3] &= has_expansion[:, None, None]
        point = (affordable[..., 2] | affordable[..., 3]).mean(axis=1)
        useful = affordable.any(axis=-1).mean(axis=1)
        point_access = point @ _EARLY_WEIGHTS
        useful_access = useful @ _EARLY_WEIGHTS

        pair_pips = pips[first] + pips[second]
        exchange = (pair_pips * (1 / np.minimum(ratios[first], ratios[second]) - 0.25)).sum(axis=1)
        quality = np.array([_pair_quality(vector) for vector in pair_pips])
        best_pips = np.array([
            max((pips[vertex].sum() for vertex in sites), default=0) for sites in available
        ])
        scores = quality + 2.2 * exchange + 0.2 * best_pips + 15 * point_access + 3 * useful_access
        for index, pair in enumerate(orders):
            cards = grant[pair[1]]
            result[pair] = {
                "score": float(scores[index]),
                "grant": cards,
                "quality": float(quality[index]),
                "point_access": float(point_access[index]),
                "useful_access": float(useful_access[index]),
                "point_by_first_turn": float(point[index, 0]),
                "useful_by_first_turn": float(useful[index, 0]),
                "frontier": sorted(available[index]),
                "frontier_pips": int(best_pips[index]),
                "resource_pips": pair_pips[index].tolist(),
                "owned_port_production": float(exchange[index]),
            }
    return result
