"""Opt-in road-funding fallback for the frozen public-planner-v5 trade experiment."""

from colonist_rl.contracts import Observation, TradeOffer
from colonist_rl.incoming_trade_risk import (
    affordable_build_points, hand_after_trade, point_build_options, possible_trade_hands,
)
from colonist_rl.planner.goal_trade import (
    _CITY, _CITY_AND_SETTLEMENT, _DEVELOPMENT, _ROAD, _SETTLEMENT, _UNIT_CARDS,
    can_propose_goal_trade,
)
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.next_turn_trade import NextTurnTradeRisk
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.planner.priced_trade import (
    _prices, protected_priced_trade_decision, recipes, recipient_incentive,
)
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances
from colonist_rl.trades import validate_trade_offer


def _affords(hand, cost):
    return all(n >= c for n, c in zip(hand, cost, strict=True))


def _road_value(hand):
    """Fraction of the six-card road-plus-settlement route already paid or reserved."""
    if not _affords(hand, _ROAD):
        return 0.0
    retained = sum(min(n-r, c) for n, r, c in zip(hand, _ROAD, _SETTLEMENT, strict=True))
    return (sum(_ROAD) + retained) / (sum(_ROAD) + sum(_SETTLEMENT))


def has_expansion_site(view):
    """No present settlement site, and one legal road reaches a productive site."""
    excluded = settlement_exclusion(view.board, view.buildings)
    distances = settlement_site_distances(view, view.player_id, excluded)
    if not distances or 0 in distances.values():
        return False
    return any(
        vertex in distances
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True)
        if tile.number
        for vertex in vertices
    )


def _prices_for_road(view):
    missing = [i for i, cost in enumerate(_ROAD) if view.hand[i] < cost]
    if len(missing) != 1 or not has_expansion_site(view):
        return ()
    index = missing[0]
    receive = _UNIT_CARDS[index]
    def value(give, receive):
        after = hand_after_trade(view.hand, give, receive)
        if not _affords(after, _ROAD):
            return 0.0
        # The existing price scorer values each retained card at 0.04.
        return _road_value(after) + 0.04 * (sum(receive) - sum(give))

    outside = max(0.0, max(
        (value(action.give, action.receive)
         for action in view.legal_actions if action.kind == "MARITIME_TRADE"), default=0.0,
    ))
    can_buy_card = any(a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions)
    candidates = []
    for give in _prices(view.hand):
        if give[index]:
            continue
        after = hand_after_trade(view.hand, give, receive)
        if can_buy_card and not _affords(after, _DEVELOPMENT):
            continue
        benefit = value(give, receive) - outside
        if benefit > 0:
            candidates.append((give, receive, index, benefit))
    return candidates


def _rank_road_prices(view, candidates):
    """Apply the frozen v5 incentive, affordable-hand, denial and win-risk terms."""
    best_score, best = 0.0, None
    for partner in view.players:
        if partner.player_id not in view.context.eligible_partners:
            continue
        options = point_build_options(view, partner.player_id)
        goals = recipes(view, partner, options)
        remaining = view.rules.victory_points - partner.victory_points
        points = dict(options)
        if _CITY in points and _SETTLEMENT in points:
            options += ((_CITY_AND_SETTLEMENT, points[_CITY] + points[_SETTLEMENT]),)
        risk = NextTurnTradeRisk.from_view(view, partner, options)
        hands = [(h, affordable_build_points(h, options))
                 for h in possible_trade_hands(view, partner.player_id)]
        if not hands:
            continue
        for give, receive, index, benefit in candidates:
            offer = TradeOffer(f"road-{view.player_id}-{view.context.version}",
                               view.player_id, partner.player_id, give, receive)
            if not validate_trade_offer(offer, view, view.context):
                continue
            score = 0.0
            for hand, before in hands:
                if not hand[index]:
                    continue
                after = hand_after_trade(hand, receive, give)
                gain = affordable_build_points(after, options)
                if before < remaining <= gain:
                    break
                incentive = recipient_incentive(hand, after, goals, before, gain)
                immediate = max(0, gain - before)
                delayed, finish = risk.measure(hand, after, immediate)
                contested = risk.contested_settlement and (
                    not _affords(hand, _SETTLEMENT) and _affords(after, _SETTLEMENT)
                )
                harm = (0.5 + partner.victory_points / view.rules.victory_points) * (
                    immediate + 0.5 * delayed + 0.5 * contested
                ) + 3 * finish
                score += (0.5 + 0.5 * (incentive > 1e-9)) * (benefit - harm)
            else:
                expected = score / len(hands)
                if expected > best_score:
                    best_score, best = expected, offer
    return best


def road_offer(view: Observation, *, finisher=None) -> TradeOffer | None:
    """The single additional proposed offer, fully guarded; call on incumbent abstention."""
    if not can_propose_goal_trade(view) or immediate_win_action(view) is not None:
        return None
    candidates = _prices_for_road(view)
    if not candidates:
        return None
    offer = _rank_road_prices(view, candidates)
    if offer is None:
        return None
    if finisher is not None and finisher.pending_proof(view) is not None:
        return None
    return None if search_turn_win(view).proof is not None else offer


class RoadTradePolicy(PlannerPolicy):
    """Try one expansion-road offer only when ordinary protected pricing abstains."""

    trade_identity = "protected-pricing-v1+expansion-road-v1"

    def propose(self, view):
        decision = protected_priced_trade_decision(view, finisher=self._finisher)
        if decision.offer is not None or decision.blocked_offer is not None:
            return decision.offer
        return road_offer(view, finisher=self._finisher)
