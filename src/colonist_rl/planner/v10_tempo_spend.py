"""Early production tempo against V9's preference for saving or buying a blind card."""

from __future__ import annotations

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Observation
from ..settlement_sites import connected_settlement_sites
from .public_turn_planner import _context_supported
from .road_plan_value import ROLLS, board_production, maritime_ratios

_CITY = "BUILD_CITY"
_SITE = "BUILD_SETTLEMENT"
_CARD = "BUY_DEVELOPMENT_CARD"
_BANK = "MARITIME_TRADE"
_WAIT = "END_TURN"
_STANDARD = RulesConfig.standard()
_COST = {kind: np.array(PUBLIC_BUILD_COSTS[kind]) for kind in (_CITY, _SITE, _CARD)}
_EARLY = {_CARD, _BANK, _WAIT, _CITY, _SITE}
_ROLLS = ROLLS[:, :8]


def _purchases(view, owned, board, player):
    income = sum(board.pips[b.vertex] * b.level for b in owned)
    # A pip of a scarce resource is worth more while the first production engine grows.
    weights = np.array([1, 1, 0.95, 1.14, 1.10]) + 2 / (4 + income)
    yields = board.pips @ weights
    ratios = maritime_ratios(board.ports, (b.vertex for b in owned))
    targets = []
    if player.cities_left:
        targets.extend((_CITY, b.vertex, yields[b.vertex]) for b in owned if b.level == 1)
    if player.settlements_left:
        for site in connected_settlement_sites(
            view.board, view.buildings, view.roads, player.player_id
        ):
            new_ratios = np.minimum(ratios, maritime_ratios(board.ports, (site,)))
            port_pips = float(income @ (1 / new_ratios - 1 / ratios))
            targets.append((_SITE, site, yields[site] + 1.5 * port_pips))
    return targets, ratios


def _income_scenarios(view, owned, board):
    production = sum(board.by_site_and_roll[b.vertex] * b.level for b in owned)
    payouts = production[_ROLLS].copy()
    tile = view.board.tiles[view.robber_tile]
    if tile.number:
        blocked = sum(b.level for b in owned if b.vertex in view.board.tile_vertices[tile.id])
        before_seven = np.cumsum(_ROLLS == 7, axis=1) == 0
        payouts[:, :, RESOURCES.index(tile.resource)] -= blocked * (
            (_ROLLS == tile.number) & before_seven
        )
    return np.cumsum(payouts, axis=1)


def _appears_fundable(hand, income, cost, ratios, discard_limit):
    """Compare having the cards at the first two own buying opportunities."""
    holdings = income + hand
    balance = holdings - cost
    affordable = (np.maximum(0, balance) // ratios).sum(axis=2) >= np.maximum(0, -balance).sum(
        axis=2
    )
    # A hand exposed on a seven cannot rely on retaining its exact recipe.
    exposed = np.maximum.accumulate((_ROLLS == 7) & (holdings.sum(axis=2) > discard_limit), axis=1)
    affordable &= ~exposed
    return float(0.7 * affordable[:, 3].mean() + 0.3 * affordable[:, 7].mean())


def choose_spend(view: Observation, incumbent: Action) -> Action:
    """Accelerate a productive early city/site through a legal purchase, exchange or short save."""
    if (
        incumbent.kind not in _EARLY
        or not _context_supported(view)
        or view.rules != _STANDARD
        or view.own_victory_points > 5
        or len(view.legal_actions) < 2
    ):
        return incumbent
    player = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    if max((p.victory_points for p in rivals), default=0) >= 8:
        return incumbent
    if incumbent.kind == _CARD and not player.has_largest_army:
        threshold = max(3, 1 + max((p.played_knights for p in rivals), default=0))
        if threshold - player.played_knights - view.development[0] == 1:
            return incumbent
    owned = [b for b in view.buildings if b.owner == view.player_id]
    if not owned or sum(b.level == 2 for b in owned) >= 2:
        return incumbent
    board = board_production(view.board)
    targets, ratios = _purchases(view, owned, board, player)
    if not targets:
        return incumbent
    legal = {(a.kind, a.target): a for a in view.legal_actions if a.kind in (_CITY, _SITE)}
    bank = [a for a in view.legal_actions if a.kind == _BANK]
    hand = np.array(view.hand)
    best, score = incumbent, 0.0
    if incumbent.kind in (_CITY, _SITE):
        score = next(
            (value for k, v, value in targets if (k, v) == (incumbent.kind, incumbent.target)), 0
        )
    for kind, site, payoff in targets:
        # Eliminate low-production sites from the economic override.
        if payoff < 7:
            continue
        action = legal.get((kind, site))
        value = payoff
        if action is None:
            # Bound the intervention to buys possible after one *legal* exchange.
            for exchange in bank:
                if np.all(hand - exchange.give + exchange.receive >= _COST[kind]):
                    price = sum(exchange.give) - sum(exchange.receive)
                    if payoff - 1.7 * price > score + 0.6:
                        best, score = exchange, payoff - 1.7 * price
            continue
        if value > score + 0.6:
            best, score = action, value
    if score > 0:
        return best
    if incumbent.kind != _CARD:
        return incumbent
    wait = next((a for a in view.legal_actions if a.kind == _WAIT), None)
    if wait is None:
        return incumbent
    income = _income_scenarios(view, owned, board)
    for kind in (_CITY, _SITE):
        if not any(k == kind and payoff >= 9 for k, _, payoff in targets):
            continue
        chance = _appears_fundable(
            hand, income, _COST[kind], ratios, view.rules.robber_discard_threshold
        )
        if chance < 0.55:
            continue
        after_draw = _appears_fundable(
            hand - _COST[_CARD], income, _COST[kind], ratios, view.rules.robber_discard_threshold
        )
        if chance - after_draw >= 0.3:
            return wait
    return incumbent
