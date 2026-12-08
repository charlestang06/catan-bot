"""Translate V9 market invitations and native first-accept receipts for desktop Practice."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass

from ..contracts import Action
from ..dynamic_market import Quote, QuoteRequest, Submission, TurnLedger
from ..dynamic_trade_policy import DynamicTradePolicy
from ..trades import validate_trade_offer


@dataclass(frozen=True)
class _Sent:
    quote: Quote
    token: Submission
    invited: dict[int, int]  # native seat -> observation seat at submission


class DesktopMarketPolicy:
    """Keep the released worker's parsing, actions and incoming-offer evaluation."""

    def __init__(self, session, pricing_policy=DynamicTradePolicy):
        self.session = session
        self.market = pricing_policy(session.policy)
        self.identity = f"{session.policy.identity}+{self.market.trade_identity}"
        session.policy = self
        self.ledger = TurnLedger()
        self.sent = {}
        self._selection = None

    def act(self, view):
        return self.market.act(view)

    def propose(self, view):
        ctx = view.context
        if (
            ctx.actor != ctx.turn_owner
            or ctx.actor != view.player_id
            or ctx.free_roads
            or ctx.discard_remaining
            or Action("END_TURN") not in view.legal_actions
            or (ctx.turn_number, ctx.version) in self.sent
        ):
            return None
        history = self.ledger.history_for(view)
        if history.remaining == 0:
            return None
        terms = self.market.propose_quote(view, history)
        if (
            terms is None
            or not terms.audience
            or len(set(terms.audience)) != len(terms.audience)
            or any(type(seat) is not int for seat in terms.audience)
            or max(sum(terms.give), sum(terms.receive)) > 2
        ):
            return None
        quote = Quote(
            f"jsettlers-{ctx.version}",
            ctx.version,
            ctx.turn_number,
            view.player_id,
            terms.audience,
            terms.give,
            terms.receive,
        )
        for seat in quote.audience:
            if (seat, quote.give, quote.receive) in history.declined or not validate_trade_offer(
                quote.for_seat(seat), view, ctx
            ):
                return None
        # Let the original parser validate and select its ordinary trade/menu
        # response. Allocate the submission only when it actually selected us.
        self._selection = (view, quote)
        return quote.for_seat(quote.audience[0])

    def _observe(self, receipts):
        observer = getattr(self.market, "observe_quote_receipt", None)
        for row in receipts:
            if (
                not isinstance(row, (list, tuple))
                or len(row) != 4
                or any(type(n) is not int for n in row)
            ):
                continue
            sequence, turn, native, accepted = row
            sent = self.sent.get((turn, sequence))
            if sent is None or native not in sent.invited or accepted not in (0, 1):
                continue
            seat = sent.invited[native]
            if accepted:
                recorded = self.ledger.settle(sent.token, sent.quote.for_seat(seat))
            else:
                recorded = self.ledger.decline(sent.token, seat, sent.quote.give, sent.quote.receive)
            if recorded and observer is not None:
                observer(sent.quote, seat, settled=bool(accepted))

    def choose(self, request):
        if len(request) not in (23, 24, 25, 26):
            raise ValueError("expected 22 Practice fields and a list of market receipts")
        first, turn = request[2], request[6]
        if request[0] is not None:
            self.ledger = TurnLedger()
            self.sent.clear()
            reset = getattr(self.market, "reset_quote_memory", None)
            if reset is not None:
                reset()
        # Explicit refusals are stamped with the *submitted* hand even when
        # Java delivers them on a request with a different hand or menu.
        self._observe(request[22])
        self.sent = {key: sent for key, sent in self.sent.items() if key[0] == turn}
        self._selection = None
        # Extended requests still reserve the receipt slot in the base decoder.
        base_request = request[:22]
        if len(request) > 23:
            base_request = [*base_request, None, *request[23:]]
        answer = self.session.choose(base_request)
        if answer[0] != -1:
            return answer
        if self._selection is None:
            raise ValueError("Practice selected an unrecognized proposal")
        view, quote = self._selection
        native = sorted((p[0] for p in request[13]), key=lambda seat: (seat - first) % 4)
        if answer != (-1, native[quote.audience[0]], *quote.give, *quote.receive):
            raise ValueError("Practice selected different trade terms or seat")
        invited = {native[seat]: seat for seat in quote.audience}
        token = self.ledger.submitted(view, QuoteRequest(quote.audience, quote.give, quote.receive))
        self.sent[(quote.turn, quote.version)] = _Sent(quote, token, invited)
        posterior = getattr(view, "hand_posterior", None)
        if posterior is not None and self.session.trace:
            print("HAND_FORECAST_QUOTE " + json.dumps({
                "observer": view.player_id, "turn": quote.turn, "particles": len(posterior.states),
                "invited": quote.audience,
                "supply": posterior.supply_probability(quote.audience, quote.receive),
                "resyncs": self.session.forecast.resyncs,
            }), file=sys.stderr)
        mask = sum(1 << seat for seat in invited)
        return (-2, mask, *quote.give, *quote.receive)
