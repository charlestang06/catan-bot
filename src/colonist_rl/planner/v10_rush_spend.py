"""Invest early in a playable development-card pipeline, then fund productive cities."""

from __future__ import annotations

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Observation
from .exact_trade import development_purchase_available
from .road_plan_value import board_production, maritime_ratios
from .v10_army_economy import _fund
from .v10_tempo_spend import _appears_fundable, _income_scenarios

_CITY, _SITE, _ROAD, _DRAW = "BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"
_KNIGHT, _MONOPOLY, _BANK, _END = "PLAY_KNIGHT_CARD", "PLAY_MONOPOLY", "MARITIME_TRADE", "END_TURN"
_COST = {kind: np.asarray(cost) for kind, cost in PUBLIC_BUILD_COSTS.items()}
_STANDARD = RulesConfig.standard()


def _active_race(view, player, rivals, income, ratios):
    """Require enough production to keep buying, and enough turns to play the Knights."""
    target = max(3, 1 + max(p.played_knights for p in rivals))
    secured = player.played_knights + view.development[0]
    missing = target - secured
    unseen_knights = (
        view.rules.development_cards[0]
        - view.development[0]
        - sum(p.played_knights for p in view.players)
    )
    # 2.8 sets per 36 dice is approximately one draw every three own turns.
    surplus = income - 2.8 * _COST[_DRAW]
    sustainable = (np.maximum(0, surplus) / ratios).sum() >= np.maximum(0, -surplus).sum()
    return (
        not player.has_largest_army
        and 0 < missing <= min(3, unseen_knights)
        and (
            view.development_cards_remaining is None or missing <= view.development_cards_remaining
        )
        and sum(view.development[:4]) < 2
        and (sustainable or missing == 1)
        and view.own_victory_points <= 6
        and max(p.victory_points for p in rivals) <= 7
    )


def _unseen_faces(view):
    counts = np.asarray(view.rules.development_cards) - view.development
    counts[0] -= sum(p.played_knights for p in view.players)
    events = {(e.sequence, e.kind) for e in view.events}
    for i, name in enumerate(DEVELOPMENT_CARDS[1:4], 1):
        counts[i] -= sum(kind == "PLAY_" + name for _, kind in events)
    return np.maximum(counts, 0)


def _draw_value(view, active, player, rivals):
    """Expected utility of ONE card. Each draw supplies exactly one of the five effects."""
    counts = _unseen_faces(view)
    if not counts.sum():
        return 0.0
    target = max(3, 1 + max(p.played_knights for p in rivals))
    missing = target - player.played_knights - view.development[0]
    # Each payable Knight supplies theft/block control plus its contribution to the award.
    # Keep victory points playable immediately. Other faces wait for an open turn slot.
    queue_discount = 0.84 ** sum(view.development[:4])
    knight = 2.7 + (5.6 + 0.45 * (3 - missing) if active else 0.0)
    utilities = np.array([knight, 3.9, 6.6, 3.6, 5.3])
    utilities[:4] *= queue_discount
    return float(counts @ utilities / counts.sum())


def _play_card(view, incumbent, player, rivals):
    if incumbent.kind not in ("ROLL", _END) or view.context.has_played_development_card:
        return incumbent
    # Prefer playing valuable Monopoly after the public roll, while its haul can be spent.
    if view.context.has_rolled and view.bank is not None:
        haul = np.asarray(view.rules.bank_resources) - view.bank - np.asarray(view.hand)
        options = [a for a in view.legal_actions if a.kind == _MONOPOLY]
        if options:
            best = max(options, key=lambda a: haul[RESOURCES.index(a.resource)])
            if haul[RESOURCES.index(best.resource)] >= 5:
                return best
    knight = next((a for a in view.legal_actions if a.kind == _KNIGHT), None)
    if knight is None:
        return incumbent
    target = max(3, 1 + max(p.played_knights for p in rivals))
    if player.has_largest_army or target - player.played_knights > 3:
        return incumbent
    # Leave the slot free for other tactical cards. A pre-roll steal on seven cards
    # creates an avoidable discard, so discharge it just before ending the turn instead.
    if not view.context.has_rolled and (
        sum(view.hand) == view.rules.robber_discard_threshold
        or any(a.kind.startswith("PLAY_") and a.kind != _KNIGHT for a in view.legal_actions)
    ):
        return incumbent
    return knight


def choose_rush_spend(view: Observation, incumbent: Action, mode="rush") -> Action:
    if mode not in ("rush", "city"):
        raise ValueError(f"unknown spending mode: {mode}")
    ctx = view.context
    if (
        view.rules != _STANDARD
        or ctx.kind not in ("TURN", "PLAY_TURN")
        or ctx.actor != ctx.turn_owner
        or ctx.actor != view.player_id
        or ctx.free_roads
        or ctx.discard_remaining
        or ctx.offer is not None
        or len(view.players) != 4
        or len(view.legal_actions) < 2
        or incumbent.kind not in {_CITY, _SITE, _ROAD, _DRAW, _BANK, _END, "ROLL"}
        or view.own_victory_points > 7
    ):
        return incumbent
    player = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    if max(p.victory_points for p in rivals) >= 9:
        return incumbent
    if mode == "rush":
        played = _play_card(view, incumbent, player, rivals)
        if played is not incumbent:
            return played
    if not ctx.has_rolled or incumbent.kind == _ROAD and player.longest_road >= 4:
        return incumbent
    owned = [b for b in view.buildings if b.owner == view.player_id]
    if not owned:
        return incumbent
    board = board_production(view.board)
    income = sum(board.pips[b.vertex] * b.level for b in owned)
    ratios = maritime_ratios(board.ports, (b.vertex for b in owned))
    race = mode == "rush" and _active_race(view, player, rivals, income, ratios)
    draw = _draw_value(view, race, player, rivals) if race or incumbent.kind == _DRAW else 0.0
    menu = {(a.kind, a.target): a for a in view.legal_actions}
    # Protect especially strong expansion sites and charge for each card lost to the bank.
    site_pips = board.pips @ np.array([0.85, 0.85, 1.0, 1.2, 1.2])
    score, best = 3.55, incumbent
    if incumbent.kind == _SITE:
        score = 4.85 + 0.15 * site_pips[incumbent.target]
        port = maritime_ratios(board.ports, (incumbent.target,))
        score += 0.28 * (income @ (1 / np.minimum(ratios, port) - 1 / ratios))
    elif incumbent.kind == _ROAD:
        score = 4.0
    elif incumbent.kind == _DRAW:
        score = draw
    city_values = {
        b.vertex: 4.55 + 0.15 * site_pips[b.vertex] + (0.95 if not race else 0)
        for b in owned
        if b.level == 1 and player.cities_left
    }
    if incumbent.kind == _CITY:
        score = city_values.get(incumbent.target, score)
    purchases = [(_CITY, v, utility) for v, utility in city_values.items()]
    if race and development_purchase_available(view):
        purchases.append((_DRAW, None, draw))
    selected_purchase = False
    for kind, target, utility in purchases:
        action, price = _fund(view, menu, kind, target, _COST[kind], ratios)
        net = utility - 0.68 * price
        if action is not None and net > score + 1e-6:
            best, score, selected_purchase = action, net, True
    if selected_purchase or incumbent.kind not in {_DRAW, _BANK, _ROAD, _SITE}:
        return best
    # Save for a city or card only if foregone spending changes funding odds in the
    # next two own turns. An unreachable goal cannot hold the hand indefinitely.
    wait = menu.get((_END, None))
    if wait is None or sum(view.hand) > view.rules.robber_discard_threshold:
        return incumbent
    goal = _DRAW if race else _CITY
    if (
        goal == incumbent.kind
        or (goal == _CITY and not city_values)
        or (goal == _DRAW and not development_purchase_available(view))
    ):
        return incumbent
    cost = _COST[goal]
    hand = np.asarray(view.hand)
    if incumbent.kind == _BANK:
        after = hand - incumbent.give + incumbent.receive
    else:
        after = hand - _COST[incumbent.kind]
    if (after < 0).any() or (hand >= cost).all():
        return incumbent
    forecast = _income_scenarios(view, owned, board)
    threshold = view.rules.robber_discard_threshold
    before = _appears_fundable(hand, forecast, cost, ratios, threshold)
    if (
        before >= 0.55
        and before - _appears_fundable(after, forecast, cost, ratios, threshold) >= 0.3
    ):
        return wait
    return incumbent
