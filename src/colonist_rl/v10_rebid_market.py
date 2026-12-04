"""Reprice a new hand after a reported surplus sale, within the normal invitation budget."""

from dataclasses import dataclass

from .contracts import ResourceVector
from .dynamic_market import QuoteRequest
from .v10_fast_market import FastAdaptiveMarket


@dataclass(frozen=True)
class _PendingPremium:
    turn: int
    player: int
    version: int
    hand_after_sale: ResourceVector
    quote: QuoteRequest
    earlier_deals: frozenset[str]

    def settled_on(self, view, history):
        return (
            view.context.turn_number == self.turn
            and view.player_id == self.player
            and view.context.version > self.version
            and view.hand == self.hand_after_sale
            and any(
                t.offer_id not in self.earlier_deals
                and t.proposer == self.player
                and t.recipient in self.quote.audience
                and t.give == self.quote.give
                and t.receive == self.quote.receive
                for t in history.settled
            )
        )


def _reverses_trades(quote, history):
    # A pair of trades or a longer series can sum to an unchanged hand. Decline
    # the extra invitation when it would undo the net effect of a recent suffix.
    balance = [r - g for g, r in zip(quote.give, quote.receive)]
    for t in reversed(history.settled):
        balance = [b + r - g for b, g, r in zip(balance, t.give, t.receive)]
        if not any(balance):
            return True
    return False


class RebidMarket(FastAdaptiveMarket):
    trade_identity = "v10-rebid-adaptive-market"

    def __init__(self, stock):
        super().__init__(stock)
        self._pending_premium = None
        self._after_sale = False

    def _quote(self, view, history, base):
        choice = super()._quote(view, history, base)
        if choice is None or choice == base:
            return base
        if (self._after_sale or history.remaining == 1) and _reverses_trades(choice, history):
            self._last = None
            return base
        hand_after_sale = tuple(
            n - g + r for n, g, r in zip(view.hand, choice.give, choice.receive)
        )
        self._pending_premium = _PendingPremium(
            view.context.turn_number,
            view.player_id,
            view.context.version,
            hand_after_sale,
            choice,
            frozenset(t.offer_id for t in history.settled),
        )
        if self._after_sale:
            self.research_changes["followup_premium_after_sale"] += 1
        return choice

    def propose_quote(self, view, history):
        pending = self._pending_premium
        self._pending_premium = None
        self._after_sale = pending is not None and pending.settled_on(view, history)
        if self._after_sale:
            self._probe_turn = None
        direct_or_premium = super().propose_quote(view, history)
        if (
            direct_or_premium is not None
            or history.remaining != 1
            or self._position is None
            or self._position.view != view
            or self._has_finish(view)
        ):
            return direct_or_premium
        # The ordinary player declined to quote, and this is the last invitation.
        # There is no fallback quote to displace and no option value to a later round.
        choice = self._quote(view, history, None)
        if choice is not None:
            self.research_changes["last_slot_premium"] += 1
        return choice
