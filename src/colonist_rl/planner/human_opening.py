"""Opening move choices fitted to four-player Division 1 tournament drafts."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files

import numpy as np

from ..board import RulesConfig
from ..contracts import RESOURCES, Action, Observation
from ..settlement_sites import settlement_exclusion
from .road_plan_value import board_production

SETTLE = "BUILD_INITIAL_SETTLEMENT"
ROAD = "BUILD_INITIAL_ROAD"
_KINDS = {SETTLE: "BUILD_SETTLEMENT", ROAD: "BUILD_ROAD"}
FEATURES = {
    SETTLE: (
        *(f"pips_{r}" for r in RESOURCES),
        *(f"portfolio_gain_{r}" for r in RESOURCES),
        "board_scarcity_share",
        "distinct_numbers_gained",
        "production_hexes",
        "generic_port",
        "special_port",
        "special_port_supply",
        "road_grant",
        "development_grant",
        "available_expansion_pips",
        "available_expansion_port",
    ),
    ROAD: (
        "next_sites",
        "next_best_pips",
        "next_best_ore_wheat",
        "next_resource_gain",
        "next_port",
        "next_port_supply",
        "next_uncontested_sites",
        "further_sites",
        "further_best_pips",
        "further_port",
        "tip_opponent_building",
    ),
}


def _nearby(board, vertex):
    return {end for mid in board.edges_by_neighbor[vertex] for end in board.edges_by_neighbor[mid]}


def _settlements(view, board, occupied):
    own = [b.vertex for b in view.buildings if b.owner == view.player_id]
    prior = board.pips[own].sum(axis=0)
    prior_rolls = board.by_site_and_roll[own].sum(axis=(0, 2)) > 0
    supply = np.maximum(board.pips.sum(axis=0) / 6, 1)
    rows = []
    for action in view.legal_actions:
        site = action.target
        pips = board.pips[site]
        rolls = board.by_site_and_roll[site]
        port = board.ports.get(site)
        available = _nearby(board, site) - occupied - {site} - set(board.edges_by_neighbor[site])
        amounts = rolls.sum(axis=0)
        port_resource = port.resource if port else None
        rows.append(
            (
                *pips,
                *(np.log1p(prior + pips) - np.log1p(prior)),
                sum(pips / supply),
                np.count_nonzero((rolls.sum(axis=1) > 0) & ~prior_rolls),
                amounts.sum(),
                bool(port and not port_resource),
                bool(port_resource),
                (prior + pips)[RESOURCES.index(port_resource)] if port_resource else 0,
                bool(own and amounts[0] and amounts[1]),
                sum(amounts[2:] > 0) if own else 0,
                max((board.pips[v].sum() for v in available), default=0),
                any(v in board.ports for v in available),
            )
        )
    return np.asarray(rows, dtype=float)


def _roads(view, board, blocked):
    own = {b.vertex for b in view.buildings if b.owner == view.player_id}
    rivals = {b.vertex for b in view.buildings if b.owner != view.player_id}
    prior = board.pips[list(own)].sum(axis=0)
    taken = {r.edge for r in view.roads}
    enemy_tips = {
        v for r in view.roads if r.owner != view.player_id for v in view.board.edges[r.edge]
    }
    threatened = enemy_tips | {v for tip in enemy_tips for v in board.edges_by_neighbor[tip]}

    def through(frontier, visited):
        return {
            v
            for mid in frontier
            if mid not in rivals
            for v, edge in board.edges_by_neighbor[mid].items()
            if edge not in taken and v not in visited
        }

    rows = []
    for action in view.legal_actions:
        a, b = view.board.edges[action.target]
        tip = b if a in own else a
        next_vertices = through({tip}, {a, b})
        further_vertices = through(next_vertices, {a, b} | next_vertices)
        sites, further = next_vertices - blocked, further_vertices - blocked
        specific = [
            board.ports[v].resource for v in sites if v in board.ports and board.ports[v].resource
        ]
        rows.append(
            (
                len(sites),
                max((board.pips[v].sum() for v in sites), default=0),
                max((board.pips[v, 3:].sum() for v in sites), default=0),
                max((sum((prior == 0) & (board.pips[v] > 0)) for v in sites), default=0),
                any(v in board.ports for v in sites),
                max((prior[RESOURCES.index(r)] for r in specific), default=0),
                len(sites - threatened),
                len(further),
                max((board.pips[v].sum() for v in further), default=0),
                any(v in board.ports for v in further),
                tip in rivals,
            )
        )
    return np.asarray(rows, dtype=float)


def opening_features(view: Observation) -> np.ndarray | None:
    """One row per original legal candidate, from the public prefix of the draft."""
    phase = view.context.kind
    if (
        phase not in _KINDS
        or view.rules != RulesConfig.standard()
        or view.context.actor != view.player_id
        or view.context.turn_owner != view.player_id
        or len(view.board.vertices) != 54
        or not view.legal_actions
        or any(a.kind != _KINDS[phase] or a.target is None for a in view.legal_actions)
    ):
        return None
    board = board_production(view.board)
    blocked = settlement_exclusion(view.board, view.buildings)
    if phase == SETTLE:
        return _settlements(view, board, blocked)
    return _roads(view, board, blocked)


@cache
def _weights():
    source = files(__package__).joinpath("human_opening_v1.json")
    document = json.loads(source.read_text(encoding="utf-8"))
    if document["features"] != {phase: list(names) for phase, names in FEATURES.items()}:
        raise ValueError("championship opening weights have an incompatible feature order")
    return {phase: np.asarray(values) for phase, values in document["coefficients"].items()}


def choose_opening(view: Observation, incumbent: Action) -> Action:
    """Choose the most likely learned opening target, using V8 for an exact tie."""
    features = opening_features(view)
    if features is None:
        return incumbent
    scores = features @ _weights()[view.context.kind]
    best = max(scores)
    return next(
        (
            action
            for action, score in zip(view.legal_actions, scores)
            if score == best and action == incumbent
        ),
        view.legal_actions[int(scores.argmax())],
    )
