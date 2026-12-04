"""Try a cheaper opening price when the same premium remains a worthwhile fallback."""

from __future__ import annotations

from dataclasses import replace
from itertools import combinations
from math import prod

import numpy as np

from .dynamic_market import QuoteRequest
from .dynamic_trade_policy import (
    DynamicTradePolicy,
    _continuation_values,
    _partner_values,
    _prices_for_goals,
    _public_hands,
    _Purchases,
)


def _quote_cost(recipients):
    # The published scorer charges 0.012 per invitation. Also charge one such
    # unit for posting a quote and waiting for an answer, regardless of audience.
    return 0.012 * (1 + len(recipients))


def _round(odds, utilities, order, prior_refusals):
    """Unconditional fill probability and value, including the prior failed round.

    One willingness threshold per seller is shared across both prices. A seller
    who refused a price with odds 0.4 only adds 0.2 probability at odds 0.6.
    Across sellers use the original 70% independent / 30% shared threshold mix.
    """
    thresholds = list(prior_refusals)
    filled = value = 0.0
    for seat in order:
        chance = odds[seat]
        marginal = max(0.0, chance - thresholds[seat])
        independent = marginal * prod(1 - p for i, p in enumerate(thresholds) if i != seat)
        shared = max(0.0, chance - max(thresholds))
        probability = 0.7 * independent + 0.3 * shared
        value += probability * utilities[seat]
        filled += probability
        thresholds[seat] = max(thresholds[seat], chance)
    return filled, value, thresholds


def _select_price(premium, prices, odds, gains, fallback_gains):
    order = tuple(range(len(premium.audience)))
    initial = (0.0,) * len(order)
    _, direct, _ = _round(odds[0], gains[0], order, initial)
    best = direct - _quote_cost(order)
    chosen = premium
    for j, price in enumerate(prices[1:], start=1):
        eligible = sorted(
            (i for i in order if odds[j, i] > 0 and gains[j, i] > 0),
            key=lambda i: -gains[j, i],
        )
        for size in range(1, len(eligible) + 1):
            for audience in combinations(eligible, size):
                filled, cheap_value, thresholds = _round(odds[j], gains[j], audience, initial)
                _, fallback_value, _ = _round(odds[0], fallback_gains, order, thresholds)
                # A failed opener still consumes one submission. Charge the
                # time and invitations for a second quote only on that branch.
                score = (
                    cheap_value
                    + fallback_value
                    - _quote_cost(audience)
                    - (1 - filled) * _quote_cost(order)
                )
                if score > best:
                    best = score
                    chosen = QuoteRequest(
                        tuple(premium.audience[i] for i in audience), price.give, price.receive
                    )
    return chosen


class NegotiatedPricePolicy(DynamicTradePolicy):
    """Use the existing premium immediately when a one-card probe would cost more."""

    trade_identity = "purchase-market-v2"

    def propose_quote(self, view, history):
        # Silence leaves willingness unknown. Exclude a retransmission of the
        # same one-card inquiry while the material position is unchanged.
        tried_singles = {key for key in history.attempted if sum(key[1]) == 1 and sum(key[2]) == 1}
        selection = (
            replace(history, declined=history.declined | tried_singles)
            if tried_singles
            else history
        )
        premium = super().propose_quote(view, selection)
        if (
            premium is None
            or history.remaining < 2
            or (sum(premium.give), sum(premium.receive)) != (2, 1)
        ):
            return premium
        units = {
            tuple(int(i == card) for i in range(5)) for card, n in enumerate(premium.give) if n
        }
        # A two-card mixed payment has two possible one-card openings. Probe at
        # most once for that fallback and overlapping audience at this position.
        if any(
            seat in premium.audience
            and get == premium.receive
            and (give in units or give == premium.give)
            for seat, give, get in history.attempted | history.declined
        ):
            return premium

        hand = np.asarray(view.hand)
        own = _Purchases(view, view.player_id)
        after_premium = hand - premium.give + premium.receive
        funded = (after_premium >= own.costs).all(-1) & ~(hand >= own.costs).all(-1)
        if history.remaining < 3 and not funded.any():
            return premium
        inverse = {(trade.receive, trade.give) for trade in history.settled}
        prices = [
            p
            for p in _prices_for_goals(view.hand, own.recipes)
            if p.receive == premium.receive
            and (p.give == premium.give or p.give in units)
            and (p.give, p.receive) not in inverse
        ]
        prices.sort(key=lambda p: p.give != premium.give)
        if len(prices) < 2:
            return premium
        give = np.asarray([p.give for p in prices])
        get = np.asarray([p.receive for p in prices])
        after = hand - give + get
        values = own.evaluate(after)
        bank_hands = [
            hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"
        ]
        outside = own.evaluate(np.asarray([hand, *bank_hands])).max()
        samples = {p: _public_hands(view, p) for p in view.context.eligible_partners}
        stocks = {p: (h > 0).mean(axis=0) for p, h in samples.items() if len(h)}
        odds = np.zeros((len(prices), len(premium.audience)))
        gains = np.zeros_like(odds)
        fallback_gains = np.zeros(len(premium.audience))
        for i, seat in enumerate(premium.audience):
            odds[:, i], gains[:, i], supply = _partner_values(
                view, seat, samples[seat], give, get, values - outside
            )
            for p, stock in stocks.items():
                if p != seat:
                    supply = np.maximum(supply, stock)
            future = _continuation_values(own, prices, after, values, supply)
            fallback_gains[i] = gains[0, i] + (future[0] if history.remaining >= 3 else 0.0)
            gains[:, i] += future

        return _select_price(premium, prices, odds, gains, fallback_gains)
