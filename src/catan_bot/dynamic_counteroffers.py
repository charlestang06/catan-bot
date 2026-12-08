"""Optional off-turn counteroffers attached to the active player's invitation."""

from __future__ import annotations

from dataclasses import dataclass

from .contracts import TradeOffer, VisibleEvent
from .dynamic_market import Event, Market, Quote
from .trades import validate_trade_offer

COUNTEROFFER_RULES = "counteroffers-v1"


@dataclass(frozen=True)
class CounterEvent(Event):
    """Original invited seat's counter, oriented to that off-turn sender."""

    counter: TradeOffer | None = None


class CounterMarket(Market):
    """One original invitation and at most one alternative per invited player.

    A counter signals that its sender will pay its stated price. The turn owner
    can select that price, pick a willing seller on the original terms, or cancel.
    Pass a recipient its own response_view and pass the owner only the public terms.
    Use the ordinary, serialized game loop to deliver events in arrival order.
    """

    def __init__(self, game, profile="proposer_selects", max_offers=3, *, public_counter_terms=False):
        super().__init__(game, profile=profile, max_offers=max_offers)
        self.public_counter_terms = public_counter_terms
        self._counters: dict[int, TradeOffer] = {}

    def post(self, proposer, version, audience, give, receive):
        quote = super().post(proposer, version, audience, give, receive)
        if self.public_counter_terms:
            self.game.record_public_trade_funding(proposer, quote.give)
        return quote

    def respond(self, quote, seat, action):
        result = super().respond(quote, seat, action)
        if self.public_counter_terms and result is None and action.kind == "ACCEPT_TRADE":
            self.game.record_public_trade_funding(seat, quote.receive)
        return result

    def _close(self, kind, seat=None):
        super()._close(kind, seat)
        self._counters.clear()

    def _close_if_exhausted(self, quote):
        if not self._counters:
            super()._close_if_exhausted(quote)

    def counter(self, quote: Quote, seat: int, give, receive) -> TradeOffer:
        """Replace this seat's reply with an alternative price. The parent stays open."""
        own = self.response_view(quote, seat)
        counter = TradeOffer(
            f"{quote.quote_id}-counter-{seat}", seat, quote.proposer, give, receive
        )
        # Off-turn sender owns its offer. Asking for unavailable cards is a
        # valid proposal; that check belongs to the turn owner's confirmation.
        if (
            not any(counter.give)
            or not any(counter.receive)
            or any(g and r for g, r in zip(counter.give, counter.receive, strict=True))
            or any(g > h for g, h in zip(counter.give, own.hand, strict=True))
            or (counter.give, counter.receive) == (quote.receive, quote.give)
        ):
            raise ValueError("counter requires a different, fundable price")
        # This seat declined the original terms while quoting a different price.
        if self.public_counter_terms:
            self.ledger.decline(self._submission, seat, quote.give, quote.receive)
        self._replies[seat] = "countered"
        self._counters[seat] = counter
        self.history.append(CounterEvent(quote, "countered", seat, counter))
        audience = (seat, quote.proposer)
        if self.public_counter_terms:
            audience = tuple(player.player_id for player in own.players)
            self.game.record_public_trade_funding(
                seat, counter.give,
                event=VisibleEvent(self.game.version, "COUNTER_POSTED", seat, quote.proposer,
                                   give=counter.give, receive=counter.receive),
            )
        self.game.record_market_post(seat, counter.give, counter.receive, visible_to=audience)
        return counter

    def counters(self, quote: Quote, owner: int) -> tuple[TradeOffer, ...]:
        self._check_open(quote)
        if type(owner) is not int or owner != quote.proposer:
            raise ValueError("counteroffers are addressed to the active player")
        return tuple(self._counters[s] for s in quote.audience if s in self._counters)

    def _check_counter(self, quote: Quote, owner: int, counter: TradeOffer):
        if not any(offer is counter for offer in self.counters(quote, owner)):
            raise ValueError("counter is no longer available")

    def reject_counter(self, quote: Quote, owner: int, counter: TradeOffer):
        self._check_counter(quote, owner, counter)
        del self._counters[counter.proposer]
        self.history.append(CounterEvent(quote, "counter_rejected", owner, counter))
        self.game.record_market_reply(owner, counter.give, counter.receive, False,
                                      visible_to=(owner, counter.proposer))
        self._close_if_exhausted(quote)

    def withdraw(self, quote: Quote, seat: int):
        self._check_open(quote)
        if type(seat) is int and seat in self._counters:
            counter = self._counters.pop(seat)
            self.history.append(CounterEvent(quote, "counter_withdrawn", seat, counter))
            self._close_if_exhausted(quote)
        else:
            super().withdraw(quote, seat)

    def accept_counter(self, quote: Quote, owner: int, counter: TradeOffer):
        self._check_counter(quote, owner, counter)
        seller = counter.proposer
        # The native engine executes a bilateral exchange from the turn owner's
        # perspective. Preserve the off-turn author and direction in CounterEvent.
        payment = Quote(
            counter.offer_id,
            quote.version,
            quote.turn,
            owner,
            (seller,),
            counter.receive,
            counter.give,
        )
        view = self.game.observe(owner)
        if not validate_trade_offer(payment.for_seat(seller), view, view.context):
            raise ValueError("active player cannot pay the counteroffer")
        self.history.append(CounterEvent(quote, "counter_selected", owner, counter))
        self.game.record_market_reply(owner, counter.give, counter.receive, True, view,
                                      visible_to=(owner, seller))
        self.active = payment
        return self._settle(payment, seller)
