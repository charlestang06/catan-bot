"""Bounded multi-recipient negotiations over the simulator's atomic bilateral trades.

The game loop owns a Market for one simulator episode and serializes calls.
A quote consumes one invitation regardless of how many recipients reply.
Ordinary game actions advance the position and invalidate any outstanding quote.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import count

from .contracts import Action, Observation, ResourceVector, TradeOffer, resource_vector
from .trades import validate_trade_offer


def can_shop(view: Observation) -> bool:
    """Return whether the active seat can start a domestic negotiation."""
    ctx = view.context
    return (
        ctx.kind == "PLAY_TURN"
        and ctx.actor == ctx.turn_owner == view.player_id
        and ctx.has_rolled
        and not ctx.free_roads
        and not ctx.discard_remaining
        and ctx.offer is None
        and bool(ctx.eligible_partners)
        and any(view.hand)
        and Action("END_TURN") in view.legal_actions
    )


@dataclass(frozen=True)
class QuoteRequest:
    """Policy output. Both baskets are oriented to the player making the offer."""

    audience: tuple[int, ...]
    give: ResourceVector
    receive: ResourceVector

    def __post_init__(self):
        object.__setattr__(self, "audience", tuple(self.audience))
        object.__setattr__(self, "give", resource_vector(self.give))
        object.__setattr__(self, "receive", resource_vector(self.receive))


@dataclass(frozen=True)
class Quote:
    quote_id: str
    version: int
    turn: int
    proposer: int
    audience: tuple[int, ...]
    give: ResourceVector
    receive: ResourceVector

    def for_seat(self, seat: int) -> TradeOffer:
        if type(seat) is not int or seat not in self.audience:
            raise ValueError("seat is outside the audience")
        return TradeOffer(self.quote_id, self.proposer, seat, self.give, self.receive)


DeclinedPrice = tuple[int, ResourceVector, ResourceVector]


@dataclass(frozen=True)
class TurnHistory:
    """The active trader's remaining submissions and observed outcomes this turn."""

    remaining: int
    declined: frozenset[DeclinedPrice] = frozenset()
    settled: tuple[TradeOffer, ...] = ()
    attempted: frozenset[DeclinedPrice] = frozenset()


@dataclass(frozen=True)
class Event:
    quote: Quote
    kind: str
    seat: int | None = None


def _material_position(view: Observation):
    """Refusals apply to the same hand, economy and board, including a return to it."""
    return (
        view.hand,
        view.development,
        view.players,
        view.buildings,
        view.roads,
        view.robber_tile,
        view.bank,
    )


@dataclass(frozen=True, eq=False)
class Submission:
    turn: int
    proposer: int
    position: tuple
    terms: QuoteRequest | None = None


class TurnLedger:
    """Per-episode record for a simulator or an adapter receiving delayed replies.

    Keep the token with the verified, submitted quote. Callers correlate receipts
    by quote and addressed seat before recording them here.
    """

    def __init__(self, max_offers: int = 3):
        if type(max_offers) is not int or max_offers < 0:
            raise ValueError("max_offers must be a nonnegative integer")
        self.max_offers = max_offers
        self._turn = None
        self._submissions: set[Submission] = set()
        self._settled: dict[Submission, TradeOffer] = {}
        self._declined: dict[tuple, set[DeclinedPrice]] = {}

    def _advance(self, view: Observation):
        ctx = view.context
        if view.player_id != ctx.turn_owner or ctx.actor != ctx.turn_owner:
            raise ValueError("trade history requires the active player's observation")
        key = (ctx.turn_number, ctx.turn_owner)
        if self._turn is not None and key != self._turn and key[0] <= self._turn[0]:
            raise ValueError("trade history received an obsolete turn")
        if key != self._turn:
            self._turn = key
            self._submissions.clear()
            self._declined.clear()
            self._settled.clear()

    def history_for(self, view: Observation) -> TurnHistory:
        self._advance(view)
        position = _material_position(view)
        attempted = frozenset(
            (seat, token.terms.give, token.terms.receive)
            for token in self._submissions
            if token.position == position and token.terms is not None
            for seat in token.terms.audience
        )
        return TurnHistory(
            self.max_offers - len(self._submissions),
            frozenset(self._declined.get(position, ())),
            tuple(self._settled.values()),
            attempted,
        )

    def submitted(self, view: Observation, terms: QuoteRequest | None = None) -> Submission:
        self._advance(view)
        if len(self._submissions) >= self.max_offers:
            raise ValueError("turn offer budget exhausted")
        token = Submission(view.context.turn_number, view.player_id, _material_position(view), terms)
        self._submissions.add(token)
        return token

    def decline(self, token: Submission, seat: int, give, receive) -> bool:
        if token not in self._submissions or token in self._settled:
            return False
        terms = (seat, resource_vector(give), resource_vector(receive))
        prices = self._declined.setdefault(token.position, set())
        if terms in prices:
            return False
        prices.add(terms)
        return True

    def settle(self, token: Submission, offer: TradeOffer) -> bool:
        if (
            token not in self._submissions
            or token in self._settled
            or offer.proposer != token.proposer
        ):
            return False
        self._settled[token] = offer
        return True


class Market:
    """Only a settlement transfers cards. Use the simulator for all ordinary actions."""

    def __init__(self, game, profile: str = "proposer_selects", max_offers: int = 3):
        if profile not in ("first_accept", "proposer_selects"):
            raise ValueError("unknown settlement profile")
        self.game = game
        self.profile = profile
        self.ledger = TurnLedger(max_offers)
        self.active: Quote | None = None
        self.history: list[Event] = []
        self._episode = game.game
        self._serial = count(1)
        self._submission: Submission | None = None
        self._replies: dict[int, str] = {}

    def _close(self, kind: str, seat: int | None = None):
        self.history.append(Event(self.active, kind, seat))
        self.active = None
        self._replies.clear()
        self._submission = None

    def _sync(self):
        if self._episode is not self.game.game:
            raise ValueError("create a new market after resetting the game")
        if self.active is not None and self.active.version != self.game.version:
            self._close("expired")

    def _check_open(self, quote: Quote):
        self._sync()
        if quote is None or self.active is not quote:
            raise ValueError("quote is no longer open")

    def _sync_turn(self, view: Observation):
        self._sync()
        ctx = view.context
        live = self.game.observe().context
        if (
            ctx != live
            or view.player_id != ctx.turn_owner
            or self.game.current_player != view.player_id
        ):
            raise ValueError("turn history requires the current turn owner's observation")

    def history_for(self, view: Observation) -> TurnHistory:
        self._sync_turn(view)
        return self.ledger.history_for(view)

    def post(self, proposer: int, version: int, audience, give, receive) -> Quote:
        view = self.game.observe()
        history = self.history_for(view)
        if self.active is not None:
            raise ValueError("another quote is open")
        if not history.remaining:
            raise ValueError("turn offer budget exhausted")
        if (
            type(proposer) is not int
            or type(version) is not int
            or view.player_id != proposer
            or version != self.game.version
            or view.context.free_roads
            or view.context.discard_remaining
            or Action("END_TURN") not in view.legal_actions
        ):
            raise ValueError("proposal requires the active player's current spending decision")
        terms = QuoteRequest(audience, give, receive)
        if not terms.audience or len(set(terms.audience)) != len(terms.audience):
            raise ValueError("expected a nonempty audience of distinct seats")
        quote = Quote(
            f"market-{version}-{next(self._serial)}",
            version,
            view.context.turn_number,
            proposer,
            terms.audience,
            terms.give,
            terms.receive,
        )
        for seat in quote.audience:
            if not validate_trade_offer(quote.for_seat(seat), view, view.context):
                raise ValueError("invalid audience, terms, or proposer inventory")
            if (seat, quote.give, quote.receive) in history.declined:
                raise ValueError("recipient already declined these terms in this position")
        self._submission = self.ledger.submitted(view, terms)
        self.active = quote
        self.history.append(Event(quote, "posted", proposer))
        self.game.record_market_post(proposer, quote.give, quote.receive)
        return quote

    def _recipient_view(self, quote: Quote, seat: int) -> Observation:
        offer = quote.for_seat(seat)
        own = self.game.observe(seat)
        context = replace(own.context, actor=seat, kind="TRADE_RESPONSE", offer=offer)
        own = replace(own, context=context)
        legal = (Action("REJECT_TRADE", offer_id=quote.quote_id),)
        if validate_trade_offer(offer, own, context):
            legal += (Action("ACCEPT_TRADE", offer_id=quote.quote_id),)
        return replace(own, legal_actions=legal)

    def response_view(self, quote: Quote, seat: int) -> Observation:
        self._check_open(quote)
        if seat in self._replies:
            raise ValueError("seat already replied")
        return self._recipient_view(quote, seat)

    def respond(self, quote: Quote, seat: int, action: Action):
        reply_view = self.response_view(quote, seat)
        if action not in reply_view.legal_actions:
            raise ValueError("illegal response to this quote")
        willing = action.kind == "ACCEPT_TRADE"
        kind = "willing" if willing else "declined"
        self._replies[seat] = kind
        self.history.append(Event(quote, kind, seat))
        self.game.record_market_reply(seat, quote.give, quote.receive, willing, reply_view)
        if not willing:
            self.ledger.decline(self._submission, seat, quote.give, quote.receive)
        if willing and self.profile == "first_accept":
            return self._settle(quote, seat)
        self._close_if_exhausted(quote)
        return None

    def _close_if_exhausted(self, quote: Quote):
        if len(self._replies) == len(quote.audience) and "willing" not in self._replies.values():
            self._close("no_partner")

    def willing(self, quote: Quote) -> tuple[int, ...]:
        self._check_open(quote)
        return tuple(s for s in quote.audience if self._replies.get(s) == "willing")

    def select(self, quote: Quote, proposer: int, seat: int):
        self._check_open(quote)
        if (
            self.profile != "proposer_selects"
            or type(proposer) is not int
            or proposer != quote.proposer
            or type(seat) is not int
            or seat not in self.willing(quote)
        ):
            raise ValueError("only the proposer can select a willing partner")
        return self._settle(quote, seat)

    def withdraw(self, quote: Quote, seat: int):
        self._check_open(quote)
        if type(seat) is not int:
            raise ValueError("invalid seat")
        if seat == quote.proposer:
            self._close("cancelled", seat)
        elif self._replies.get(seat) == "willing":
            self._replies[seat] = "withdrawn"
            self.history.append(Event(quote, "withdrawn", seat))
            self._close_if_exhausted(quote)
        else:
            raise ValueError("only an outstanding quote or willingness can be withdrawn")

    def expire(self, quote: Quote):
        self._check_open(quote)
        self._close("expired")

    def _settle(self, quote: Quote, seat: int):
        owner = self.game.observe()
        offer = quote.for_seat(seat)
        payment = Action("ACCEPT_TRADE", offer_id=quote.quote_id)
        if not validate_trade_offer(offer, owner, owner.context) or (
            payment not in self._recipient_view(quote, seat).legal_actions
        ):
            self._close("expired")
            raise ValueError("quote can no longer be funded")
        self.game.offer_trade(offer, market_settlement=True)
        result = self.game.step(payment)
        self.ledger.settle(self._submission, offer)
        self._close("settled", seat)
        return result
