"""Public-information partner and price selection for immediate point builds."""

from dataclasses import dataclass
from itertools import combinations_with_replacement

from ..contracts import Action, Observation, TradeOffer
from ..incoming_trade_risk import (
    affordable_build_points,
    hand_after_trade,
    point_build_options,
    possible_trade_hands,
)
from ..settlement_sites import connectable_road_edges
from ..trades import validate_trade_offer
from .exact_trade import fills_purchase, spend_options
from .goal_trade import (
    _BUILDINGS,
    _CITY,
    _CITY_AND_SETTLEMENT,
    _DEVELOPMENT,
    _ROAD,
    _SETTLEMENT,
    _UNIT_CARDS,
    _readiness,
    can_propose_goal_trade,
)
from .immediate_turn_win import immediate_win_action
from .next_turn_trade import NextTurnTradeRisk
from .turn_win_search import TurnWinPolicy, search_turn_win


def recipes(view, player, options):
    result = [(_DEVELOPMENT, 0.8)]
    costs = dict(options)
    result.extend(
        (cost, weight) for cost, weight in ((_CITY, 1.3), (_SETTLEMENT, 1.2)) if cost in costs
    )
    if player.roads_left and connectable_road_edges(
        view.board, view.buildings, view.roads, player.player_id
    ):
        result.append((_ROAD, 0.5))
    return result


def recipient_incentive(hand, after, goals, before_points, after_points):
    """Recipe progress and a small preference for retaining more cards."""
    return (
        _readiness(after, goals)
        - _readiness(hand, goals)
        + 0.08 * (sum(after) - sum(hand))
        + 0.45 * (after_points - before_points)
    )


def _prices(hand):
    for size in (1, 2):
        for indices in combinations_with_replacement(range(len(hand)), size):
            price = tuple(indices.count(i) for i in range(len(hand)))
            if all(h >= p for h, p in zip(hand, price, strict=True)):
                yield price


def propose_priced_trade(view: Observation, *, exact_trades: bool = False) -> TradeOffer | None:
    """Frozen price selector with its original single-action finish guard."""
    if not can_propose_goal_trade(view) or immediate_win_action(view) is not None:
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    options = tuple(
        pair for pair in point_build_options(view, view.player_id) if pair[0] in _BUILDINGS
    )
    if not options:
        return None
    goals = recipes(view, own, options)
    readiness = _readiness(view.hand, goals)

    def value(hand):
        gain = affordable_build_points(hand, options)
        if gain:
            residual = max(
                _readiness(tuple(h - c for h, c in zip(hand, cost, strict=True)), goals)
                for cost, points in options
                if points == gain and all(h >= c for h, c in zip(hand, cost, strict=True))
            )
        else:
            residual = _readiness(hand, goals)
        return gain * (2 if own.victory_points + gain >= view.rules.victory_points else 1) + (
            0.15 * (residual - readiness) + 0.04 * (sum(hand) - sum(view.hand))
        )

    outside = max(
        0.0,
        max(
            (
                value(hand_after_trade(view.hand, a.give, a.receive))
                for a in view.legal_actions
                if a.kind == "MARITIME_TRADE"
            ),
            default=0.0,
        ),
    )
    costs = spend_options(view).values() if exact_trades else None
    candidates = []
    for give in _prices(view.hand):
        for index, receive in enumerate(_UNIT_CARDS):
            if give[index]:
                continue
            if costs is not None and not fills_purchase(view.hand, give, receive, costs):
                continue
            after = hand_after_trade(view.hand, give, receive)
            if affordable_build_points(after, options) and value(after) > outside:
                candidates.append((give, receive, index, value(after) - outside))
    if not candidates:
        return None

    best_score, best_offer = 0.0, None
    for partner in view.players:
        if partner.player_id not in view.context.eligible_partners:
            continue
        rival_options = point_build_options(view, partner.player_id)
        rival_goals = recipes(view, partner, rival_options)
        remaining = view.rules.victory_points - partner.victory_points
        costs = dict(rival_options)
        if _CITY in costs and _SETTLEMENT in costs:
            rival_options += ((_CITY_AND_SETTLEMENT, costs[_CITY] + costs[_SETTLEMENT]),)
        risk = NextTurnTradeRisk.from_view(view, partner, rival_options)
        hands = [
            (hand, affordable_build_points(hand, rival_options))
            for hand in possible_trade_hands(view, partner.player_id)
        ]
        if not hands:
            continue
        for give, receive, index, benefit in candidates:
            offer = TradeOffer(
                f"priced-{view.player_id}-{view.context.version}",
                view.player_id,
                partner.player_id,
                give,
                receive,
            )
            if not validate_trade_offer(offer, view, view.context):
                continue
            score = 0.0
            for hand, before in hands:
                if not hand[index]:
                    continue
                after = hand_after_trade(hand, receive, give)
                points = affordable_build_points(after, rival_options)
                if before < remaining <= points:
                    break
                incentive = recipient_incentive(hand, after, rival_goals, before, points)
                weight = 0.5 + 0.5 * (incentive > 1e-9)
                immediate = max(0, points - before)
                delayed, finish = risk.measure(hand, after, immediate)
                contested = risk.contested_settlement and affordable_build_points(
                    after, ((_SETTLEMENT, 1),)
                ) > affordable_build_points(hand, ((_SETTLEMENT, 1),))
                harm = (0.5 + partner.victory_points / view.rules.victory_points) * (
                    immediate + 0.5 * delayed + 0.5 * contested
                ) + 3 * finish
                score += weight * (benefit - harm)
            else:
                expected = score / len(hands)
                if expected > best_score:
                    best_score, best_offer = expected, offer
    return best_offer


@dataclass(frozen=True)
class ProtectedPriceDecision:
    offer: TradeOffer | None
    blocked_offer: TradeOffer | None = None
    winning_route: tuple[Action, ...] = ()


def protected_priced_trade_decision(
    view: Observation, *, finisher: TurnWinPolicy | None = None, exact_trades: bool = False
) -> ProtectedPriceDecision:
    """Check an otherwise sendable offer against the planner's public finish proofs."""
    offer = propose_priced_trade(view, exact_trades=exact_trades)
    if offer is None:
        return ProtectedPriceDecision(None)
    proof = finisher.pending_proof(view) if finisher is not None else None
    if proof is None:
        proof = search_turn_win(view).proof
    if proof is not None:
        return ProtectedPriceDecision(None, offer, proof.route)
    return ProtectedPriceDecision(offer)


def propose_protected_priced_trade(view: Observation) -> TradeOffer | None:
    """Select a priced offer at a fresh decision, preserving a certified same-turn win."""
    return protected_priced_trade_decision(view).offer
