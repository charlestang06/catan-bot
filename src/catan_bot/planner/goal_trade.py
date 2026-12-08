"""Conservative one-for-one domestic offers for immediate public build goals."""

from __future__ import annotations

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Observation, PublicPlayer, ResourceVector, TradeOffer
from ..incoming_trade_risk import (
    affordable_build_points,
    hand_after_trade,
    point_build_options,
    possible_trade_hands,
)
from ..settlement_sites import connectable_road_edges
from ..trades import validate_trade_offer
from .immediate_turn_win import immediate_win_action
from .policy import PlannerPolicy

_STANDARD = RulesConfig.standard()
_CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
_SETTLEMENT = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_DEVELOPMENT = PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]
_BUILDINGS = frozenset((_CITY, _SETTLEMENT))
_CITY_AND_SETTLEMENT = tuple(c + s for c, s in zip(_CITY, _SETTLEMENT, strict=True))
_UNIT_CARDS = tuple(
    tuple(int(i == j) for j in range(len(RESOURCES))) for i in range(len(RESOURCES))
)


def _readiness(hand, recipes):
    return max(
        (
            weight * sum(min(h, c) for h, c in zip(hand, cost, strict=True)) / sum(cost)
            for cost, weight in recipes
        ),
        default=0.0,
    )


def _partner_rank(view: Observation, partner: PublicPlayer, candidates):
    """Yield net benefit estimates using bounded public hand samples."""
    hands = possible_trade_hands(view, partner.player_id)
    if not hands:
        return
    options = point_build_options(view, partner.player_id)
    points_by_cost = dict(options)
    recipes = [(_DEVELOPMENT, 0.8)] if view.development_cards_remaining != 0 else []
    recipes.extend(
        (cost, weight)
        for cost, weight in ((_CITY, 1.3), (_SETTLEMENT, 1.2))
        if cost in points_by_cost
    )
    if partner.roads_left and connectable_road_edges(
        view.board, view.buildings, view.roads, partner.player_id
    ):
        recipes.append((_ROAD, 0.5))
    remaining = view.rules.victory_points - partner.victory_points
    if _CITY in points_by_cost and _SETTLEMENT in points_by_cost:
        combined_gain = points_by_cost[_CITY] + points_by_cost[_SETTLEMENT]
        if combined_gain >= remaining:
            # Upgrading an existing settlement preserves the other connected site.
            options += ((_CITY_AND_SETTLEMENT, combined_gain),)
    prior = [
        (hand, affordable_build_points(hand, options), _readiness(hand, recipes)) for hand in hands
    ]
    for give_index, receive_index, gain in candidates:
        give = _UNIT_CARDS[give_index]
        receive = _UNIT_CARDS[receive_index]
        useful = point_gain = 0
        for hand, before_points, before_readiness in prior:
            if not hand[receive_index]:
                continue
            after = hand_after_trade(hand, receive, give)
            after_points = affordable_build_points(after, options)
            if before_points < remaining <= after_points:
                break
            point_gain += max(0, after_points - before_points)
            useful += _readiness(after, recipes) > before_readiness
        else:
            # Unaffordable hands count against the estimate. Discount enabling
            # an opponent build more strongly as they approach the target.
            risk_weight = 0.5 + partner.victory_points / view.rules.victory_points
            net = (gain * useful - risk_weight * point_gain) / len(hands)
            if net > 0:
                rank = (net, gain, useful / len(hands), -partner.player_id)
                offer = TradeOffer(
                    f"goal-{view.player_id}-{view.context.version}",
                    view.player_id,
                    partner.player_id,
                    give,
                    receive,
                )
                yield rank, offer


def can_propose_goal_trade(view: Observation) -> bool:
    context = view.context
    return not (
        view.rules != _STANDARD
        or view.board.version != "hex-v1"
        or view.schema_version != 1
        or context.kind not in ("PLAY_TURN", "TURN")
        or context.actor != context.turn_owner
        or context.actor != view.player_id
        or not context.has_rolled
        or context.offer is not None
        or context.free_roads
        or context.discard_remaining
        or not context.eligible_partners
        or not any(action.kind == "END_TURN" for action in view.legal_actions)
        or any(action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT") for action in view.legal_actions)
    )


def propose_goal_trade(view: Observation) -> TradeOffer | None:
    """Ask for a card that enables a city or connected settlement this turn."""
    if not can_propose_goal_trade(view):
        return None
    context = view.context
    options = tuple(
        (cost, gain)
        for cost, gain in point_build_options(view, view.player_id)
        if cost in _BUILDINGS
    )
    if not options or affordable_build_points(view.hand, options):
        return None
    if any(
        affordable_build_points(hand_after_trade(view.hand, action.give, action.receive), options)
        for action in view.legal_actions
        if action.kind == "MARITIME_TRADE"
    ):
        return None
    candidates = []
    for give_index, count in enumerate(view.hand):
        if not count:
            continue
        for receive_index, receive in enumerate(_UNIT_CARDS):
            if give_index == receive_index:
                continue
            after: ResourceVector = hand_after_trade(view.hand, _UNIT_CARDS[give_index], receive)
            gain = affordable_build_points(after, options)
            if gain:
                candidates.append((give_index, receive_index, gain))
    if not candidates:
        return None

    best = max(
        (
            (rank, offer)
            for partner in view.players
            if partner.player_id in context.eligible_partners
            and partner.player_id != view.player_id
            for rank, offer in _partner_rank(view, partner, candidates)
            if validate_trade_offer(offer, view, context)
        ),
        key=lambda pair: pair[0],
        default=None,
    )
    return best[1] if best is not None else None


class GoalTradePlannerPolicy(PlannerPolicy):
    """Full-game planner with goal-directed player-to-player proposals."""

    trade_identity = "goal-directed-one-for-one-v1"

    def _propose(self, view: Observation) -> TradeOffer | None:
        if immediate_win_action(view) is not None:
            return None
        return propose_goal_trade(view)
