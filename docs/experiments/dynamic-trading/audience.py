"""Single-quote negotiation experiment over FourPlayerGame's bilateral settlement.

Create one Market per game. The caller delivers replies in arrival order and calls
expire when a reply window closes. Each responder gets its own ordinary player
view. No backend receives an offer until the profile has chosen one counterparty.
"""

from dataclasses import dataclass, replace
from itertools import count

from colonist_rl.contracts import Action, ResourceVector, TradeOffer
from colonist_rl.trades import validate_trade_offer


@dataclass(frozen=True)
class Quote:
    quote_id: str
    version: int
    proposer: int
    audience: tuple[int, ...]
    give: ResourceVector
    receive: ResourceVector

    def for_seat(self, seat):
        if type(seat) is not int or seat not in self.audience:
            raise ValueError("seat is outside the audience")
        return TradeOffer(self.quote_id, self.proposer, seat, self.give, self.receive)


@dataclass(frozen=True)
class Event:
    quote: Quote
    kind: str
    seat: int | None


class Market:
    """Synchronous referee. Only the settlement event represents payment."""

    def __init__(self, game, profile):
        if profile not in ("first_accept", "proposer_selects"):
            raise ValueError("unknown settlement profile")
        self.game = game
        self.profile = profile
        self.active = None
        self.history = []
        self._serial = count(1)
        self._replies = {}

    def _close(self, kind, seat=None):
        self.history.append(Event(self.active, kind, seat))
        self.active = None
        self._replies = {}

    def _expire_if_game_advanced(self):
        if self.active is not None and self.active.version != self.game.version:
            self._close("expired")

    def _check_open(self, quote):
        self._expire_if_game_advanced()
        if self.active is None or quote != self.active:
            raise ValueError("quote is no longer open")

    def post(self, proposer, version, audience, give, receive):
        self._expire_if_game_advanced()
        view = self.game.observe()
        if self.active is not None:
            raise ValueError("another quote is open")
        if (
            type(proposer) is not int
            or view.player_id != proposer
            or version != view.context.version
            or Action("END_TURN") not in view.legal_actions
        ):
            raise ValueError("proposal requires the active player's current spending decision")
        audience = tuple(audience)
        if not audience or len(audience) != len(set(audience)):
            raise ValueError("expected a nonempty audience of distinct seats")
        quote = Quote(
            f"audience-{version}-{next(self._serial)}",
            version,
            proposer,
            audience,
            tuple(give),
            tuple(receive),
        )
        if not all(validate_trade_offer(quote.for_seat(s), view, view.context) for s in audience):
            raise ValueError("invalid audience, terms, or proposer inventory")
        self.active = quote
        self.history.append(Event(quote, "posted", proposer))
        return quote

    def response_view(self, quote, seat):
        self._check_open(quote)
        offer = quote.for_seat(seat)
        if seat in self._replies:
            raise ValueError("seat already replied")
        own = self.game.observe(seat)
        context = replace(own.context, actor=seat, kind="TRADE_RESPONSE", offer=offer)
        own = replace(own, context=context)
        legal = (Action("REJECT_TRADE", offer_id=quote.quote_id),)
        if validate_trade_offer(offer, own, context):
            legal += (Action("ACCEPT_TRADE", offer_id=quote.quote_id),)
        return replace(own, legal_actions=legal)

    def respond(self, quote, seat, action):
        if action not in self.response_view(quote, seat).legal_actions:
            raise ValueError("illegal response to this quote")
        willing = action.kind == "ACCEPT_TRADE"
        self._replies[seat] = willing
        self.history.append(Event(quote, "willing" if willing else "declined", seat))
        if willing and self.profile == "first_accept":
            return self._settle(quote, seat)
        self._close_if_no_partner(quote)
        return None

    def _close_if_no_partner(self, quote):
        if len(self._replies) == len(quote.audience) and not any(self._replies.values()):
            self._close("no_partner")

    def willing(self, quote):
        self._check_open(quote)
        return tuple(s for s in quote.audience if self._replies.get(s))

    def select(self, quote, proposer, seat):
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

    def withdraw(self, quote, seat):
        self._check_open(quote)
        if type(seat) is not int:
            raise ValueError("invalid seat")
        if seat == quote.proposer:
            self._close("cancelled", seat)
        elif self._replies.get(seat):
            self._replies[seat] = False
            self.history.append(Event(quote, "withdrawn", seat))
            self._close_if_no_partner(quote)
        else:
            raise ValueError("only an outstanding quote or willingness can be withdrawn")

    def expire(self, quote):
        self._check_open(quote)
        self._close("expired")

    def _settle(self, quote, seat):
        # Single-threaded, with an unchanged native game version. The simulator
        # validates each party and owns the inventory changes and public ledger.
        self.game.offer_trade(quote.for_seat(seat))
        result = self.game.step(Action("ACCEPT_TRADE", offer_id=quote.quote_id))
        self._close("settled", seat)
        return result
