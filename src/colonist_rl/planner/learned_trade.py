"""Opt-in planner with the STAC-trained resource and recipient score for extra offers."""

import numpy as np

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES, Observation, TradeOffer
from ..incoming_trade_risk import (
    affordable_build_points,
    hand_after_trade,
    point_build_options,
    possible_trade_hands,
)
from ..settlement_sites import connectable_road_edges, connected_settlement_sites
from .goal_trade import (
    _CITY,
    _CITY_AND_SETTLEMENT,
    _SETTLEMENT,
    _UNIT_CARDS,
    can_propose_goal_trade,
)
from .immediate_turn_win import immediate_win_action
from .policy import PlannerPolicy
from .priced_trade import _prices, protected_priced_trade_decision
from .road_building_finish import find_road_building_finish
from .turn_win_search import search_turn_win

# Frozen conditional-logit coefficients, in the feature order assembled below.
# The training split and feature names are in trade-scorer-replay/learned-choice.json.
_WEIGHTS = (
    -1.286935796421,
    1.861719220058,
    1.031414739924,
    0.641456027732,
    0.336300188369,
    1.129539833742,
    -0.164507377807,
    0.099669358897,
)
_POINTS = {"BUILD_CITY", "BUILD_SETTLEMENT"}
_EXPANSION = {"BUILD_ROAD", "BUY_DEVELOPMENT_CARD"}


def _spend_options(view):
    actor = view.player_id
    own = next(p for p in view.players if p.player_id == actor)
    # Knights remain public after play. Other action cards can disappear from
    # public counts, so allow for their entire initial supply having been used.
    other_actions = sum(
        n
        for kind, n in zip(DEVELOPMENT_CARDS, view.rules.development_cards, strict=True)
        if kind not in ("KNIGHT", "VICTORY_POINT")
    )
    removed_upper_bound = other_actions + sum(
        p.development_count + p.played_knights for p in view.players
    )
    dev_stock = sum(view.rules.development_cards) > removed_upper_bound or any(
        a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions
    )
    available = {
        "BUILD_CITY": own.cities_left
        and any(b.owner == actor and b.level == 1 for b in view.buildings),
        "BUILD_SETTLEMENT": own.settlements_left
        and connected_settlement_sites(view.board, view.buildings, view.roads, actor),
        "BUILD_ROAD": own.roads_left
        and connectable_road_edges(view.board, view.buildings, view.roads, actor),
        "BUY_DEVELOPMENT_CARD": dev_stock,
    }
    return {kind: PUBLIC_BUILD_COSTS[kind] for kind, allowed in available.items() if allowed}


def _affordable_kinds(hand, options):
    return {
        kind
        for kind, cost in options.items()
        if all(n >= k for n, k in zip(hand, cost, strict=True))
    }


def _progress(hand, options):
    return max(
        (
            sum(min(n, k) for n, k in zip(hand, cost, strict=True)) / sum(cost)
            for cost in options.values()
        ),
        default=0.0,
    )


def _production_shares(view):
    production = np.zeros(len(RESOURCES))
    levels = {b.vertex: b.level for b in view.buildings if b.owner == view.player_id}
    for tile in view.board.tiles:
        if tile.number and tile.id != view.robber_tile:
            buildings = sum(levels.get(v, 0) for v in view.board.tile_vertices[tile.id])
            production[RESOURCES.index(tile.resource)] += buildings * (6 - abs(7 - tile.number))
    return production / max(1.0, float(production.sum()))


def _recipient_can_trade(view, offer):
    seat = offer.recipient
    hands = possible_trade_hands(view, seat, required=offer.receive)
    if not hands:
        return False
    remaining = view.rules.victory_points - next(
        p.victory_points for p in view.players if p.player_id == seat
    )
    if remaining > 4:
        return True  # No modeled building combination adds more than four points.
    options = point_build_options(view, seat)
    gains = dict(options)
    if _CITY in gains and _SETTLEMENT in gains:
        options += ((_CITY_AND_SETTLEMENT, gains[_CITY] + gains[_SETTLEMENT]),)
    for hand in hands:
        after = hand_after_trade(hand, offer.receive, offer.give)
        if (
            affordable_build_points(hand, options)
            < remaining
            <= affordable_build_points(after, options)
        ):
            return False
    return True


def _ranked_fallback(view):
    if sum(view.hand) < 2 or not can_propose_goal_trade(view):
        return None
    options = _spend_options(view)
    before = _affordable_kinds(view.hand, options)
    needed = _EXPANSION.intersection(options) - before
    for action in view.legal_actions:
        if action.kind == "MARITIME_TRADE":
            needed -= _affordable_kinds(
                hand_after_trade(view.hand, action.give, action.receive), options
            )
    if not needed:
        return None

    production = _production_shares(view)
    before_progress = _progress(view.hand, options)
    players = {p.player_id: p for p in view.players}
    beliefs = {b.player_id: b.expected for b in view.beliefs}
    # Preserve the fitted model's stable price, resource and clockwise tie order.
    partners = sorted(
        view.context.eligible_partners, key=lambda p: (p - view.player_id) % len(players)
    )
    availability = {}
    for p in partners:
        expected = beliefs.get(p, (players[p].resource_count / 5,) * 5)
        availability[p] = tuple(min(1.0, max(0.0, count)) for count in expected)
    offers, features = [], []
    for give in _prices(view.hand):
        size = sum(give)
        paid = [(j, n / size) for j, n in enumerate(give) if n]
        given_supply = sum(production[j] * share for j, share in paid)
        for i, receive in enumerate(_UNIT_CARDS):
            if give[i]:
                continue
            after = hand_after_trade(view.hand, give, receive)
            after_kinds = _affordable_kinds(after, options)
            new = after_kinds - before
            if len(after_kinds) <= len(before) or not (new & needed):
                continue
            price = (
                size - 1,
                bool(new & _POINTS),
                bool(new & _EXPANSION),
                _progress(after, options) - before_progress,
                given_supply - production[i],
            )
            for p in partners:
                avail = availability[p]
                scarcity = sum(share * (1 - avail[j]) for j, share in paid)
                features.append(
                    (
                        *price,
                        avail[i],
                        scarcity,
                        players[p].victory_points / view.rules.victory_points,
                    )
                )
                offers.append(
                    TradeOffer(
                        f"choice-{view.player_id}-{view.context.version}",
                        view.player_id,
                        p,
                        give,
                        receive,
                    )
                )
    if offers:
        scores = np.asarray(features, dtype=float) @ np.asarray(_WEIGHTS)
        for i in np.argsort(-scores, kind="stable"):
            if _recipient_can_trade(view, offers[i]):
                return offers[i]
    return None


class LearnedTradePlanner(PlannerPolicy):
    """Keep protected prices and rank extra offers that fund roads or development cards."""

    trade_identity = "protected-pricing+conditional-logit-road-dev-v1"

    def propose(self, view: Observation) -> TradeOffer | None:
        incumbent = protected_priced_trade_decision(view, finisher=self._finisher)
        if incumbent.blocked_offer is not None:
            return None
        offer = incumbent.offer
        if offer is None:
            offer = _ranked_fallback(view)
            if offer is None:
                return None
            if (
                immediate_win_action(view) is not None
                or self._finisher.pending_proof(view) is not None
                or search_turn_win(view).proof is not None
            ):
                return None
        if self._road_building_finish and find_road_building_finish(view):
            return None
        return offer
