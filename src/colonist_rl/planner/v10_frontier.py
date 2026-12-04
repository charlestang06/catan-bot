"""Choose an opening or paid road by the settlements and subsequent city it can fund."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache

import numpy as np

from ..board import RulesConfig
from ..contracts import Action, Observation, Road
from ..settlement_sites import settlement_exclusion
from .race_to_ten import _trail_length
from .road_continuation import _distances
from .road_plan_value import (
    HORIZON,
    ROAD_COST,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    city_times,
    maritime_ratios,
    settlement_payment,
)

_STANDARD = RulesConfig.standard()


@lru_cache(maxsize=512)
def _site_income(board, vertex):
    return _own_turn_income(board_production(board).by_site_and_roll[vertex])


def _funding_paths(view, board, own, excluded, opening):
    hand = np.asarray(view.hand)
    if not opening:
        hand = hand - ROAD_COST
    holdings = sum(_site_income(view.board, b.vertex) * b.level for b in own) + hand
    if opening and len(own) == 1:
        # Each sampled future gets a plausible remote return pick and a grant.
        # Outside the local frontier, this grant cannot assume the site being evaluated.
        local = _distances(view, view.roads, 3)
        candidates = set(range(len(view.board.vertices))) - excluded - set(local)
        current = board.pips[own[0].vertex]
        best = sorted(candidates, key=lambda v: (-(board.pips[v] @ (1 + 3 / (3 + current))), v))[:8]
        for row in range(len(holdings)):
            if best:
                site = best[row % len(best)]
                holdings[row] += _site_income(view.board, site)[row] + board.by_site_and_roll[
                    site
                ].sum(axis=0)
    return holdings


def _pressure(view, open_sites, neighbors, opening):
    # A rival can deny a vertex by settling it or a currently legal adjacent site.
    risk = {v: 0.0 for v in open_sites}
    for rival in view.players:
        if rival.player_id == view.player_id or not rival.settlements_left:
            continue
        distances = _distances(replace(view, player_id=rival.player_id), view.roads, 1)
        ready = min(1.0, (1 + rival.resource_count) / 5)
        for v in open_sites:
            nearest = min(
                (distances.get(p, 2) for p in (v, *neighbors[v]) if p in open_sites), default=2
            )
            risk[v] = max(risk[v], (0.70, 0.30, 0.03)[nearest] * ready)
    if opening:
        remaining = max(0, 2 * len(view.players) - len(view.buildings))
        pips = board_production(view.board).pips.sum(axis=1)
        for v in open_sites:
            risk[v] = max(risk[v], min(0.60, 0.035 * remaining * (0.5 + pips[v] / 7)))
    return risk


def _robust_value(options, neighbors):
    """Use a distinct fallback if an opponent claims the most attractive vertex."""
    ranked = sorted(options, key=lambda x: -x[1])
    best = 0.0
    for site, value, risk in ranked[:3]:
        backup = next((v for s, v, _ in ranked if s != site and s not in neighbors[site]), 0.0)
        best = max(best, value - risk * max(0.0, value - backup))
    return best


def choose_frontier(view: Observation, incumbent: Action, *, phase="both") -> Action:
    if phase not in ("both", "opening", "paid"):
        raise ValueError(f"unknown frontier phase: {phase}")
    ctx = view.context
    opening = ctx.kind == "BUILD_INITIAL_ROAD"
    paid = ctx.kind in ("PLAY_TURN", "TURN") and ctx.has_rolled and not ctx.free_roads
    if (
        not (opening or paid)
        or phase == "opening"
        and not opening
        or phase == "paid"
        and not paid
        or incumbent.kind != "BUILD_ROAD"
        or view.rules != _STANDARD
        or ctx.actor != view.player_id
        or ctx.offer is not None
        or ctx.discard_remaining
        or len(view.players) != 4
    ):
        return incumbent
    choices = [a for a in view.legal_actions if a.kind == incumbent.kind]
    if len(choices) < 2 or incumbent not in choices:
        return incumbent
    own = [b for b in view.buildings if b.owner == view.player_id]
    if not own:
        return incumbent
    player = next(p for p in view.players if p.player_id == view.player_id)
    occupied = {r.edge for r in view.roads}
    choices = [a for a in choices if a.target not in occupied]
    if incumbent not in choices:
        return incumbent
    limit = min(2, max(0, player.roads_left - 1))
    board = board_production(view.board)
    excluded = settlement_exclusion(view.board, view.buildings)
    open_sites = set(range(len(view.board.vertices))) - excluded
    neighbors = board.edges_by_neighbor
    ratios = maritime_ratios(board.ports, (b.vertex for b in own))
    holdings = _funding_paths(view, board, own, excluded, opening)
    risk = _pressure(view, open_sites, neighbors, opening)
    pips = sum(board.pips[b.vertex] * b.level for b in own)
    base_trail = tuple(view.board.edges[r.edge] for r in view.roads if r.owner == view.player_id)
    blocked = frozenset(b.vertex for b in view.buildings if b.owner != view.player_id)
    road_target = max(
        5, 1 + max(p.longest_road for p in view.players if p.player_id != view.player_id)
    )
    funding = [
        settlement_payment(holdings, SETTLEMENT_COST + d * ROAD_COST, ratios)
        for d in range(limit + 1)
    ]
    prices = {}

    def opportunity(site, distance):
        key = (site, distance)
        if key not in prices:
            first, paid_hand = funding[distance]
            ratio = np.minimum(ratios, maritime_ratios(board.ports, (site,)))
            city = city_times(holdings, _site_income(view.board, site), first, paid_hand, ratio)
            income = board.pips[site]
            effective_yield = income @ (1 + 1.8 / (3 + pips)) + 2 * (pips + income) @ (
                1 / ratio - 1 / ratios
            )
            # Discount the new point, its additional production and the funded next city.
            first_value = (first < HORIZON) * 0.84**first
            city_value = (city < HORIZON) * 0.84**city
            value = float((first_value * (1 + effective_yield / 8) + city_value).mean())
            delay = 1.0 if opening else float((first != 0).mean())
            prices[key] = (site, value, risk[site] * delay)
        return prices[key]

    def value(action):
        roads = (*view.roads, Road(action.target, view.player_id))
        distances = _distances(view, roads, limit)
        options = [
            opportunity(s, d)
            for s, d in distances.items()
            if s in open_sites and player.settlements_left
        ]
        length = _trail_length((*base_trail, view.board.edges[action.target]), blocked)
        award = 4.0 if not player.has_longest_road and length >= road_target else 0.0
        if 3 <= length and length >= road_target - 2:
            award += 0.12 * max(0, length - player.longest_road)
        return _robust_value(options, neighbors) + award

    # Incumbent wins exact ties, including two roads that leave all timed options identical.
    return max(choices, key=lambda a: (value(a), a == incumbent))
