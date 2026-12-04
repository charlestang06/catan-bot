"""Coordinate a legal domestic sale with a Monopoly played on the same turn."""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from ..contracts import RESOURCES, Action
from ..dynamic_trade_policy import (
    DynamicTradePolicy,
    _best_quote,
    _partner_values,
    _Price,
    _public_hands,
    _Purchases,
)
from ..incoming_trade_risk import hand_after_trade, point_build_options
from .priced_trade import _prices


@dataclass(frozen=True)
class _Reclaim:
    owner: int
    turn: int
    hand: tuple[int, ...]
    declaration: Action


def _holdings(view):
    """Return conservative and central estimates of the cards a declaration would take."""
    if view.bank is not None:
        cards = np.asarray(view.rules.bank_resources) - view.bank - view.hand
        return cards, cards
    beliefs = {b.player_id: b for b in view.beliefs}
    lower, central = np.zeros(5, int), np.zeros(5)
    for player in view.players:
        if player.player_id != view.player_id:
            belief = beliefs.get(player.player_id)
            if belief is None:
                central += player.resource_count / 5
            else:
                lower += belief.lower
                central += belief.expected
    possible = np.asarray(view.rules.bank_resources) - view.hand
    return lower, np.minimum(np.maximum(lower, np.floor(central)), possible).astype(int)


def _reclaim_quote(view, history, plays):
    own = _Purchases(view, view.player_id)
    hand = np.asarray(view.hand)
    lower, holdings = _holdings(view)
    unit = np.eye(5, dtype=int)
    after_monopoly = hand + unit * holdings[:, None]
    available = [i for i in range(5) if RESOURCES[i] in plays]
    safe = hand + unit * lower[:, None]
    if own.can_win(safe[available]).any():
        # Honor an already fundable certain finish without any reliance on a consenting seller.
        return None
    outside = max(own.evaluate(hand), max(own.evaluate(after_monopoly[available])))
    point_costs = np.asarray(
        [cost for cost, _ in point_build_options(view, view.player_id)]
    ).reshape(-1, 5)
    inverse = {(offer.receive, offer.give) for offer in history.settled}
    partners = tuple(view.context.eligible_partners)
    samples = [_public_hands(view, seat) for seat in partners]
    if not any(len(h) for h in samples):
        return None
    offered = np.maximum.reduce([h.max(axis=0) for h in samples if len(h)])
    prices, targets = [], []
    for i in available:
        if not hand[i]:
            continue
        wanted = np.minimum(2, offered).copy()
        wanted[i] = 0
        requests = tuple(_prices(tuple(wanted)))
        for amount in range(1, min(2, hand[i]) + 1):
            payment = tuple(map(int, unit[i] * amount))
            for received in requests:
                if (payment, received) not in inverse:
                    prices.append(_Price(payment, received, ()))
                    targets.append(i)
    if not prices:
        return None
    target = np.asarray(targets)
    give = np.asarray([p.give for p in prices])
    receive = np.asarray([p.receive for p in prices])
    # Payment is reclaimed in full, so the final hand equals the original hand plus
    # rivals' previous stock of the named resource and the goods paid by the buyer.
    after = after_monopoly[target] + receive
    value = own.evaluate(after) - outside
    point = ((after[:, None, :] >= point_costs).all(axis=2)).any(axis=1)
    already_point = ((hand >= point_costs).all(axis=1)).any()
    # A small speculative haul spends a scarce development card. Release it only
    # for a newly funded point purchase or a four-card swing (haul plus proceeds).
    ready = (point & ~already_point) | (holdings[target] + receive.sum(axis=1) >= 4)
    value = np.where(ready & (value > 0.15), value, 0)
    if not value.any():
        return None
    # Recipients assess the purchase as an ordinary exchange: they cannot see our card.
    visible_gain = own.evaluate(hand - give + receive) - own.evaluate(hand)
    odds = np.zeros((len(partners), len(prices)))
    for j, (seat, hands) in enumerate(zip(partners, samples, strict=True)):
        if not len(hands):
            continue
        odds[j], _, _ = _partner_values(view, seat, hands, give, receive, visible_gain)
        for k, p in enumerate(prices):
            term = (seat, p.give, p.receive)
            if term in history.declined or term in history.attempted:
                odds[j, k] = 0
    # The buyer keeps none of our payment after the declaration. The ordinary
    # market's invitation cost still charges speculative or redundant asks.
    quote = _best_quote(prices, list(partners), odds, np.broadcast_to(value, odds.shape))
    if quote is None:
        return None
    resource = RESOURCES[next(i for i, n in enumerate(quote.give) if n)]
    return quote, plays[resource]


class PressureMarketPolicy(DynamicTradePolicy):
    trade_identity = "v10-monopoly-sale"

    def __init__(self, stock):
        super().__init__(stock)
        self.pending = None
        self.research_changes = Counter()

    def _reclaim(self, view):
        plan = self.pending
        if (
            plan is not None
            and plan.owner == view.player_id
            and plan.turn == view.context.turn_number
            and plan.hand == view.hand
            and plan.declaration in view.legal_actions
        ):
            return plan.declaration
        return None

    def propose_quote(self, view, history):
        if self._reclaim(view) is not None:
            return None
        ctx = view.context
        if (
            history.remaining < 1
            or ctx.kind not in ("PLAY_TURN", "TURN")
            or not ctx.has_rolled
            or ctx.actor != view.player_id
            or ctx.turn_owner != view.player_id
            or ctx.free_roads
            or ctx.offer is not None
            or ctx.discard_remaining
            or not ctx.eligible_partners
            or Action("END_TURN") not in view.legal_actions
        ):
            return super().propose_quote(view, history)
        self.pending = None
        plays = {
            a.resource: a
            for a in view.legal_actions
            if a.kind == "PLAY_MONOPOLY" and a.resource in RESOURCES
        }
        if plays and not self._has_finish(view):
            self.research_changes["monopoly_quote_menus"] += 1
            proposal = _reclaim_quote(view, history, plays)
            if proposal is not None:
                quote, declaration = proposal
                self.pending = _Reclaim(
                    view.player_id,
                    ctx.turn_number,
                    hand_after_trade(view.hand, quote.give, quote.receive),
                    declaration,
                )
                self.research_changes["monopoly_sale_quotes"] += 1
                return quote
        return super().propose_quote(view, history)

    def act(self, view):
        declare = self._reclaim(view)
        if declare is not None:
            self.pending = None
            if not self._has_finish(view):
                self.research_changes["monopoly_sale_then_reclaim"] += 1
                return declare
        return self.stock.act(view)
