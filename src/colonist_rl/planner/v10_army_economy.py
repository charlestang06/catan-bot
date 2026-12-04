"""Buy score-producing assets along a city and Largest Army route with public card supply."""

from __future__ import annotations

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation
from .destination_roads import _routes
from .exact_trade import development_purchase_available
from .immediate_turn_win import immediate_win_action
from .public_turn_planner import _context_supported
from .road_plan_value import board_production, maritime_ratios

_CITY, _SITE, _ROAD, _CARD = "BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"
_KNIGHT, _BANK, _WAIT = "PLAY_KNIGHT_CARD", "MARITIME_TRADE", "END_TURN"
_COST = {kind: np.asarray(cost) for kind, cost in PUBLIC_BUILD_COSTS.items()}
_STANDARD = RulesConfig.standard()


def _card_value(view, player, rivals):
    """Value a blind purchase using public availability and the queue of cards we can play."""
    held = view.development
    knight_target = max(3, 1 + max(p.played_knights for p in rivals))
    need = max(0, knight_target - player.played_knights - held[0])
    # Purchased cards and unknown rivals' cards are exchangeable. Publicly played
    # action cards leave that pool; our own observed cards are known exactly.
    remaining = np.asarray(view.rules.development_cards) - np.asarray(held)
    remaining[0] -= sum(p.played_knights for p in view.players)
    for i, kind in enumerate(("PLAY_YEAR_OF_PLENTY", "PLAY_MONOPOLY", "PLAY_ROAD_BUILDING"), 1):
        remaining[i] -= len({e.sequence for e in view.events if e.kind.startswith(kind)})
    remaining = np.maximum(remaining, 0)
    if not remaining.sum():
        return 0.0
    prob_knight, _, _, _, prob_point = remaining / remaining.sum()
    backlog = sum(held[:4])
    score = 3.4 + 2.0 * prob_point + 0.15 * min(8, view.own_victory_points)
    if not player.has_largest_army and need and need <= remaining[0]:
        # Buying the Knight that takes the award is more urgent than a first Knight.
        score += prob_knight * (3.25 - 0.35 * min(5, need))
        if any(p.has_largest_army for p in rivals) and need <= 2:
            score += 0.45
    if view.own_victory_points >= 8:
        score += 3.0 * prob_point
    return score - 0.65 * max(0, backlog - 1)


def _fund(view, menu, kind, target, cost, ratios):
    """Price a complete purchase now, returning an actual first action from the menu."""
    hand = np.asarray(view.hand)
    deficit = np.maximum(0, cost - hand)
    missing = int(deficit.sum())
    if not missing:
        direct = menu.get((kind, target))
        return direct, 0
    # Reserve every ingredient of the intended purchase before selling surplus.
    surplus = np.maximum(0, hand - cost)
    if view.bank is not None and np.any(deficit > view.bank):
        return None, 0
    # A legal first exchange also permits older adapters with no visible bank.
    # For multi-step trades require visible stock for the full basket.
    if view.bank is None and missing > 1:
        return None, 0
    prices = sorted(int(ratios[i]) for i in range(5) for _ in range(surplus[i] // ratios[i]))
    if len(prices) < missing:
        return None, 0
    for action in view.legal_actions:
        if action.kind != _BANK:
            continue
        give, receive = np.asarray(action.give), np.asarray(action.receive)
        if give.sum() == prices[0] and (give <= surplus).all() and (receive <= deficit).all():
            return action, sum(prices[:missing]) - missing
    return None, 0


def _knight(view, incumbent, player, rivals):
    legal = next((a for a in view.legal_actions if a.kind == _KNIGHT), None)
    if legal is None or incumbent.kind not in ("ROLL", _WAIT):
        return incumbent
    if any(a.kind.startswith("PLAY_") and a.kind != _KNIGHT for a in view.legal_actions):
        return incumbent
    if not view.context.has_rolled and sum(view.hand) == view.rules.robber_discard_threshold:
        return incumbent
    threshold = max(3, 1 + max(p.played_knights for p in rivals))
    # Play before a road/award race consumes another rotation, or clear a backlog.
    if (not player.has_largest_army and player.played_knights < threshold) or view.development[
        0
    ] >= 2:
        return legal
    return incumbent


def choose_army_economy(view: Observation, incumbent: Action) -> Action:
    """Compare complete city, expansion or blind-card purchases against holding."""
    ctx = view.context
    if (
        view.rules != _STANDARD
        or ctx.actor != view.player_id
        or ctx.turn_owner != view.player_id
        or ctx.kind not in ("PLAY_TURN", "TURN")
        or len(view.players) != 4
        or incumbent.kind not in {_CITY, _SITE, _ROAD, _CARD, _BANK, _WAIT, "ROLL"}
    ):
        return incumbent
    player = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    if incumbent.kind == "ROLL" or incumbent.kind == _WAIT:
        knight = _knight(view, incumbent, player, rivals)
        if knight != incumbent:
            return knight
    if not _context_supported(view) or immediate_win_action(view) is not None:
        return incumbent
    # Keep the stock choice for closer contests over the road award.
    if incumbent.kind == _ROAD and player.longest_road >= 4:
        return incumbent
    owned = [b for b in view.buildings if b.owner == view.player_id]
    if not owned:
        return incumbent
    board = board_production(view.board)
    income = sum(board.pips[b.vertex] * b.level for b in owned)
    ratios = maritime_ratios(board.ports, (b.vertex for b in owned))
    site_values = board.pips @ (np.array([0.85, 0.85, 1.1, 1.35, 1.4]) + 1.5 / (3 + income))
    menu = {(a.kind, a.target): a for a in view.legal_actions}
    goals = []
    if player.cities_left:
        for b in owned:
            if b.level == 1:
                early_engine = 0.7 if all(home.level == 1 for home in owned) else 0.0
                goals.append(
                    (
                        _CITY,
                        b.vertex,
                        _COST[_CITY],
                        4.75 + 0.12 * site_values[b.vertex] + early_engine,
                    )
                )
    if player.settlements_left:
        # The third productive building also adds a future city slot. Include
        # the price of a connecting road when both pieces can be afforded now.
        limit = int(player.roads_left > 0 and len(owned) < 4)
        for site, paths in _routes(view, limit).items():
            port = maritime_ratios(board.ports, (site,))
            port_gain = float(income @ (1 / np.minimum(ratios, port) - 1 / ratios))
            value = 4.0 + 0.12 * site_values[site] + 0.24 * port_gain + 0.65 * (len(owned) < 3)
            path = min(paths, key=lambda route: (len(route), route))
            if path:
                goals.append((_ROAD, path[0], _COST[_SITE] + _COST[_ROAD], value - 0.65))
            else:
                goals.append((_SITE, site, _COST[_SITE], value))
    if development_purchase_available(view):
        goals.append((_CARD, None, _COST[_CARD], _card_value(view, player, rivals)))
    best = incumbent
    highest = float("-inf")
    for kind, target, cost, value in goals:
        first, price = _fund(view, menu, kind, target, cost, ratios)
        if first is not None:
            score = value - 0.32 * price
            if score > highest or (score == highest and first == incumbent):
                highest, best = score, first
    return best
