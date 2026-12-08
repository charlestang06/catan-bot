"""Bounded trade sequences on the production market, using only the acting seat's view."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import prod

import numpy as np

from .dynamic_market import QuoteRequest
from .dynamic_trade_policy import (
    DynamicTradePolicy,
    _partner_values,
    _prices_for_goals,
    _public_hands,
    _Purchases,
)
from .incoming_trade_risk import (
    affordable_build_points,
    hand_after_trade,
    point_build_options,
    protect_against_winning_trade,
)
from .negotiated_pricing import _quote_cost, _round
from .planner.opening_portfolios import _port_ratios
from .planner.v9_trade import _current_accept_action, _sample_hands


@dataclass(frozen=True)
class _Offer:
    request: QuoteRequest
    group: tuple
    order: tuple
    odds: tuple
    gains: tuple
    followup: tuple
    world_odds: np.ndarray | None = None


def _joint_round(option, gains, prior, weights):
    """Price the next round within each possible deal of cards, then average."""
    thresholds = np.array(prior, copy=True)
    independent = np.prod(1 - thresholds, axis=0)
    highest = thresholds.max(axis=0)
    still_open = (0.7 * independent + 0.3 * (1 - highest)) @ weights
    if still_open < 1e-9:
        return 0.0, 0.0, thresholds
    value = filled = 0.0
    for i in option.order:
        chance = option.world_odds[i]
        marginal = np.maximum(0.0, chance - thresholds[i])
        independent = np.prod(1 - np.delete(thresholds, i, axis=0), axis=0)
        shared = np.maximum(0.0, chance - highest)
        probability = (0.7 * marginal * independent + 0.3 * shared) @ weights
        value += probability * gains[i]
        filled += probability
        thresholds[i] = np.maximum(thresholds[i], chance)
        highest = np.maximum(highest, chance)
    return value / still_open - _quote_cost(option.order), min(1.0, filled / still_open), thresholds


def _choose_sequence(options, remaining, refusals, weights=None):
    """Reconsider price, requested basket and audience when the preceding offer fails."""
    zero = (
        (0.0,) * len(options[0].odds) if weights is None else np.zeros_like(options[0].world_odds)
    )

    def evaluate(option, budget, memory):
        prior = memory.get(option.group, zero)
        gains = option.gains
        if budget > 1:
            gains = tuple(a + b for a, b in zip(gains, option.followup, strict=True))
        if weights is not None:
            return _joint_round(option, gains, prior, weights)
        still_open = 0.7 * prod(1 - p for p in prior) + 0.3 * (1 - max(prior))
        if still_open < 1e-9:
            return 0.0, 0.0, prior
        filled, value, thresholds = _round(option.odds, gains, option.order, prior)
        return (
            (value / still_open) - _quote_cost(option.order),
            min(1.0, filled / still_open),
            thresholds,
        )

    # Keep at most five plausible openers and evaluate all remaining refusal sequences.
    shortlist = sorted(options, key=lambda o: evaluate(o, remaining, refusals)[0], reverse=True)[:5]

    def choose(available, budget, memory):
        best, score = None, 0.0
        for option in available:
            value, chance, thresholds = evaluate(option, budget, memory)
            if chance <= 0:
                continue
            if budget > 1 and chance < 1:
                later = [other for other in available if other is not option]
                _, fallback = choose(later, budget - 1, {**memory, option.group: thresholds})
                value += (1 - chance) * fallback
            if value > score:
                best, score = option, value
        return best, score

    return choose(shortlist, min(3, remaining), refusals)[0]


def _second_deals(own, prices, after, values, outside, odds, gains):
    """Price a second trade with a different seller after the first one settled."""
    extra = np.zeros_like(gains)
    unit = {tuple(int(i == card) for i in range(5)): card for card in range(5)}
    indices = {
        (unit[p.give], unit[p.receive]): j
        for j, p in enumerate(prices)
        if p.give in unit and p.receive in unit
    }
    legs = [
        (j, pay, get, indices[(pay, get)])
        for j, price in enumerate(prices)
        for pay, get in price.followups
        if (pay, get) in indices
    ]
    if not legs:
        return extra
    first, give, receive, second = np.asarray(legs).T
    hands = after[first].copy()
    rows = np.arange(len(legs))
    hands[rows, give] -= 1
    hands[rows, receive] += 1
    improvement = own.evaluate(hands) - values[first]
    # The second seller keeps its cards after someone else took the first deal.
    # Reuse its existing willingness estimate and charge the incremental aid to that seller.
    aid = np.maximum(0.0, values[second, None] - outside - gains[second])
    second_value = odds[second] * (improvement[:, None] - aid) - 0.024
    for seller in range(odds.shape[1]):
        different = np.arange(odds.shape[1]) != seller
        if different.any():
            best = np.maximum(0, second_value[:, different].max(axis=1))
            np.maximum.at(extra[:, seller], first, best)
    return extra


def _contingent_quote(view, history, forecast=None):
    own = _Purchases(view, view.player_id)
    inverse = {(t.receive, t.give) for t in history.settled}
    prices = [
        p for p in _prices_for_goals(view.hand, own.recipes) if (p.give, p.receive) not in inverse
    ]
    give = np.array([p.give for p in prices])
    receive = np.array([p.receive for p in prices])
    hand = np.asarray(view.hand)
    after = hand - give + receive
    values = own.evaluate(after)
    ports = [hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"]
    outside = own.evaluate(np.asarray([hand, *ports])).max()
    partners = tuple(view.context.eligible_partners)
    odds = np.zeros((len(prices), len(partners)))
    gains = np.zeros_like(odds)
    world_odds = None
    if forecast is not None and forecast.world_weights is not None:
        world_odds = np.zeros((*odds.shape, len(forecast.world_weights)))
    for seat_index, seat in enumerate(partners):
        if forecast is not None:
            odds[:, seat_index], gains[:, seat_index], _, rates = forecast.evaluate(
                view, seat, give, receive, values - outside
            )
            if world_odds is not None:
                world_odds[:, seat_index] = rates
            continue
        hands = _public_hands(view, seat)
        if len(hands):
            odds[:, seat_index], gains[:, seat_index], _ = _partner_values(
                view, seat, hands, give, receive, values - outside
            )

    # A refusal of one price informs another price only for the same wanted basket
    # and payment currencies. Silence prevents resending the exact inquiry only.
    groups = [(p.receive, tuple(i for i, n in enumerate(p.give) if n)) for p in prices]
    refusals = {}
    for j, p in enumerate(prices):
        for i, seat in enumerate(partners):
            terms = (seat, p.give, p.receive)
            if terms in history.declined:
                if world_odds is None:
                    thresholds = refusals.setdefault(groups[j], [0.0] * len(partners))
                    thresholds[i] = max(thresholds[i], odds[j, i])
                else:
                    thresholds = refusals.setdefault(groups[j], np.zeros_like(world_odds[j]))
                    np.maximum(thresholds[i], world_odds[j, i], out=thresholds[i])
            if terms in history.attempted or terms in history.declined:
                odds[j, i] = 0.0
                if world_odds is not None:
                    world_odds[j, i] = 0.0

    extra = (
        _second_deals(own, prices, after, values, outside, odds, gains)
        if history.remaining > 1
        else np.zeros_like(gains)
    )
    options = []
    for j, price in enumerate(prices):
        total = gains[j] + extra[j]
        order = tuple(
            int(i) for i in np.argsort(-total, kind="stable") if odds[j, i] * total[i] > 0.012
        )
        if order:
            audience = tuple(partners[i] for i in order)
            options.append(
                _Offer(
                    QuoteRequest(audience, price.give, price.receive),
                    groups[j],
                    order,
                    tuple(odds[j]),
                    tuple(gains[j]),
                    tuple(extra[j]),
                    world_odds[j] if world_odds is not None else None,
                )
            )
    if not options:
        return None
    weights = forecast.world_weights if world_odds is not None else None
    choice = _choose_sequence(options, history.remaining, refusals, weights)
    return choice.request if choice else None


def _port_can_fund(hand, cost, ratios, bank):
    missing = np.maximum(0, cost - hand)
    if not missing.any():
        return True
    return bool(
        bank is not None
        and (missing <= bank).all()
        and (np.maximum(0, hand - cost) // ratios).sum() >= missing.sum()
    )


def _refusal_leaves_build(view):
    """Can the proposer still fund the same point build after we decline?"""
    offer = view.context.offer
    own_options = point_build_options(view, view.player_id)
    own_after = hand_after_trade(view.hand, offer.receive, offer.give)
    if affordable_build_points(own_after, own_options) <= affordable_build_points(
        view.hand, own_options
    ):
        return False
    hands = _sample_hands(view, offer.proposer, offer.give)
    costs = [np.asarray(cost) for cost, _ in point_build_options(view, offer.proposer)]
    ratios = np.asarray(_port_ratios(view, offer.proposer))
    if view.bank is not None:
        bank = np.asarray(view.bank)
    else:
        # Conservation gives a usable lower bound even in adapters that hide bank stock.
        upper = {b.player_id: np.asarray(b.upper) for b in view.beliefs}
        other_cards = sum(
            np.minimum(upper.get(p.player_id, p.resource_count), p.resource_count)
            for p in view.players
            if p.player_id != view.player_id
        )
        bank = np.maximum(0, np.asarray(view.rules.bank_resources) - view.hand - other_cards)
    affected = reproducible = 0
    for sample in hands:
        before = np.asarray(sample)
        after = before - offer.give + offer.receive
        enabled = [cost for cost in costs if (after >= cost).all() and not (before >= cost).all()]
        if enabled:
            affected += 1
            reproducible += all(_port_can_fund(before, cost, ratios, bank) for cost in enabled)
    # Keep the incumbent when the offer's purpose is ambiguous in most public hands.
    return affected > 0 and affected * 2 >= len(hands) and reproducible == affected


class V10TradePolicy(DynamicTradePolicy):
    trade_identity = "v10-contingent-market"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def propose_quote(self, view, history):
        # The incumbent checks the real offer menu and preserves certified winning lines.
        incumbent = super().propose_quote(view, history)
        if incumbent is None:
            return None
        self.research_changes["outgoing_evaluated"] += 1
        request = _contingent_quote(
            view, history, self._forecast_hands(view, view.context.eligible_partners)
        )
        self.research_changes["outgoing_changed"] += request != incumbent
        return request

    def act(self, view):
        incumbent = self.stock.act(view)
        if view.context.kind != "TRADE_RESPONSE" or incumbent.kind != "REJECT_TRADE":
            return incumbent
        accept = _current_accept_action(view)
        if accept is None or protect_against_winning_trade(view, accept) != accept:
            return incumbent
        self.research_changes["seller_rejections_evaluated"] += 1
        if _refusal_leaves_build(view):
            self.research_changes["seller_rejections_changed"] += 1
            return accept
        return incumbent


class MarginalV10TradePolicy(V10TradePolicy):
    """Use forecast hand marginals in V10's original scalar offer calculations."""

    uses_hand_forecast = True
    trade_identity = "v10-contingent-market+forecast-hands"


class ForecastV10TradePolicy(V10TradePolicy):
    """Apply V10's contingent pricing to observer-specific joint hand forecasts."""

    uses_hand_forecast = True
    joint_hand_pricing = True
    trade_identity = "v10-contingent-market+hand-forecast"
