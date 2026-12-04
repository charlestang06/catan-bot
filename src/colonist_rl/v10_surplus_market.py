"""Sell a resource for two useful cards when the focal seat has an offer to spare."""

from collections import Counter
from itertools import combinations_with_replacement

import numpy as np

from .contracts import Action
from .dynamic_trade_policy import (
    DynamicTradePolicy,
    _best_quote,
    _partner_values,
    _Price,
    _public_hands,
    _Purchases,
)
from .planner.v9_trade import _current_accept_action, _sample_hands

_UNIT = np.eye(5, dtype=int)
_BASKETS = tuple(
    _Price(tuple(_UNIT[i].tolist()), tuple((_UNIT[j] + _UNIT[k]).tolist()), ())
    for i in range(5)
    for j, k in combinations_with_replacement(range(5), 2)
    if i not in (j, k)
)


class SurplusMarket(DynamicTradePolicy):
    trade_identity = "surplus-two-card-sales"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def propose_quote(self, view, history):
        incumbent = super().propose_quote(view, history)
        ctx = view.context
        if (
            ctx.kind not in {"PLAY_TURN", "TURN"}
            or not ctx.has_rolled
            or ctx.free_roads
            or ctx.actor != view.player_id
            or ctx.turn_owner != view.player_id
            or ctx.offer is not None
            or ctx.discard_remaining
            or not ctx.eligible_partners
            or Action("END_TURN") not in view.legal_actions
            or not any(view.hand)
            or history.remaining < 1
            or (incumbent and history.remaining < 3)
            or self._has_finish(view)
        ):
            return incumbent
        inverse = {(t.receive, t.give) for t in history.settled}
        prices = [
            p
            for p in _BASKETS
            if all(h >= g for h, g in zip(view.hand, p.give, strict=True))
            and (p.give, p.receive) not in inverse
        ]
        if not prices:
            return incumbent
        hand = np.asarray(view.hand)
        give = np.array([p.give for p in prices])
        get = np.array([p.receive for p in prices])
        own = _Purchases(view, view.player_id)
        delta = own.evaluate(hand - give + get) - own.evaluate(hand)
        # When replacing an affordable direct quote, demand clear extra economic value.
        if incumbent is not None:
            direct = own.evaluate(hand - incumbent.give + incumbent.receive) - own.evaluate(hand)
            delta -= max(0.0, 0.5 * direct)
        partners = ctx.eligible_partners
        odds = np.zeros((len(partners), len(prices)))
        utility = np.zeros_like(odds)
        for i, seat in enumerate(partners):
            possible = _public_hands(view, seat)
            if not len(possible):
                continue
            odds[i], utility[i], _ = _partner_values(view, seat, possible, give, get, delta)
            for j, price in enumerate(prices):
                if (seat, price.give, price.receive) in history.attempted:
                    odds[i, j] = 0
            # Filling a one-for-two sale is worthwhile only with plausible supply.
            odds[i, odds[i] < 0.12] = 0
        sale = _best_quote(prices, partners, odds, utility - 0.08)
        if sale and sale != incumbent:
            self.research_changes["surplus_offer"] += 1
            return sale
        return incumbent


class ReservedSeller(DynamicTradePolicy):
    """Compare both sides' funded purchases before selling to an active buyer."""

    trade_identity = "seat-aware-reservation"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def act(self, view):
        move = self.stock.act(view)
        if move.kind != "ACCEPT_TRADE" or _current_accept_action(view) is None:
            return move
        offer = view.context.offer
        samples = _sample_hands(view, offer.proposer, offer.give)
        if not samples:
            return move
        own = _Purchases(view, view.player_id)
        theirs = _Purchases(view, offer.proposer)
        net = np.array(offer.give) - offer.receive
        hand = np.array(view.hand)
        hands = np.asarray(samples)
        our_gain = own.evaluate(hand + net) - own.evaluate(hand)
        their_gain = (theirs.evaluate(hands - net) - theirs.evaluate(hands)).mean()
        buyer = next(p for p in view.players if p.player_id == offer.proposer)
        leader = max(p.victory_points for p in view.players if p.player_id != view.player_id)
        share = 0.80 if buyer.victory_points >= leader else 0.42
        if our_gain + 0.10 < share * max(0.0, their_gain):
            self.research_changes["withheld_sale"] += 1
            return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        return move
