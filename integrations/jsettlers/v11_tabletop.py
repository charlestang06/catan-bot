"""Run the frozen posterior-counter V11 policy at a local tabletop Practice seat."""

import json
import sys
import time
from collections import Counter
from dataclasses import replace

from open_seat_v10 import UnsupportedRules, card_object, cards
from tabletop_observer import PublicTable

from colonist_rl.contracts import TradeOffer
from colonist_rl.dynamic_market import Quote, can_shop
from colonist_rl.dynamic_play import V11_COUNTER_INCUMBENT, dynamic_v11_player


class V11Table(PublicTable):
    """Use public referee steps to reconcile proposed and settled V11 trades."""

    def __init__(self, before, policy):
        super().__init__(before, policy)
        self.pending_post = None
        self.audience = ()
        self.answers = {}
        self.counts = Counter()

    def step(self, msg):
        n, actor = msg["n"], msg["seat"]
        kind, *payload = msg["action"]
        own = self.own_submission
        resolved = None
        if kind == "offer":
            self.audience = tuple(payload[0]["to"])
            self.answers.clear()
        elif kind in {"respond", "counter"}:
            if actor not in self.audience or actor in self.answers:
                raise ValueError("Reply does not identify a new invited seller")
            self.answers[actor] = kind == "counter" or payload[0]["accept"]
        all_declined = (
            kind == "respond"
            and len(self.answers) == len(self.audience)
            and not any(self.answers.values())
        )
        if own is not None and kind in {"confirm", "cancel"}:
            _, quote, _ = own
            if not self.offer or actor != quote.proposer or self.offer[0] != quote.quote_id:
                raise ValueError("Settlement does not identify the live V11 invitation")
            if kind == "confirm":
                seller = payload[0]["partner"]
                revised_price = self.counters.get(seller)
                if revised_price is None:
                    resolved = quote.for_seat(seller)
                    self.counts["bought_original"] += 1
                else:
                    give, receive = revised_price
                    resolved = TradeOffer(
                        f"{quote.quote_id}-counter-{seller}", actor, seller, give, receive
                    )
                    self.counts["bought_revised"] += 1
        elif kind == "confirm" and payload[0]["partner"] == self.seat:
            label = "sold_revised" if self.seat in self.counters else "sold_original"
            self.counts[label] += 1

        super().step(msg)
        if kind in {"confirm", "cancel"} or all_declined:
            if own is not None:
                self.policy.observe_own_settlement(own[1], resolved)
            self.audience = ()
            self.answers.clear()
            self.offer = self.own_submission = None

        if kind == "offer" and actor == self.seat:
            pending = self.pending_post
            if pending is None or pending[0] != n:
                raise ValueError("V11's authoritative offer has no matching proposal")
            _, view, terms = pending
            price = payload[0]
            if (set(price["to"]), cards(price["give"]), cards(price["get"])) != (
                set(terms.audience), terms.give, terms.receive
            ):
                raise ValueError("Authoritative V11 offer differs in audience or price")
            quote = Quote(self.offer[0], view.context.version, self.turn, self.seat,
                          terms.audience, terms.give, terms.receive)
            self.own_submission = (view, quote, self.market.submitted(view, terms))
            self.policy.observe_own_post(view, quote)
            self.counts["offers"] += 1
            self.pending_post = None
        elif self.pending_post is not None and n >= self.pending_post[0]:
            # Count proposals only after the referee broadcasts the matching offer.
            self.pending_post = None

    def _choose_price(self, msg):
        if self.own_submission is None:
            raise ValueError("V11 price selection is missing the original decision")
        posted_view, quote, _ = self.own_submission
        view, confirmed, willing, counters = self.prices(msg)
        if (quote.quote_id, quote.turn, quote.proposer, set(quote.audience), quote.give, quote.receive) != (
            confirmed.quote_id, confirmed.turn, confirmed.proposer, set(confirmed.audience),
            confirmed.give, confirmed.receive
        ):
            raise ValueError("V11 price menu belongs to another invitation")
        willing = tuple(seat for seat in quote.audience if seat in willing)
        revised = {price.proposer: price for price in counters}
        counters = tuple(revised[seat] for seat in quote.audience if seat in revised)
        if msg["state"]["offer"].get("counters"):
            # The current owner view includes public funding signals revealed by sellers.
            live_quote = replace(quote, version=view.context.version)
            choice = self.policy.choose_deal(view, live_quote, willing, counters)
        elif willing and self.policy.requests_original_review(posted_view):
            choice = self.policy.choose_deal(posted_view, quote, willing, ())
        else:
            partner = self.policy.choose_partner(posted_view, quote, willing)
            choice = None if partner is None else quote.for_seat(partner)

        if choice is None:
            wire = ["cancel"]
        elif any(choice is price for price in counters):
            wire = ["confirm", {"partner": choice.proposer}]
        elif choice in [quote.for_seat(seller) for seller in willing]:
            wire = ["confirm", {"partner": choice.recipient}]
        else:
            raise ValueError("V11 returned a price that the referee never offered")
        if wire not in msg["legal"]:
            raise ValueError("V11 selection is outside the payable live menu")
        return wire

    def decide(self, msg):
        self.record_main_menu(msg)
        legal, prompt = msg["legal"], msg["state"]["prompt"]
        if prompt == "pick_partner":
            return self._choose_price(msg)
        view, menu = self._observation(msg)
        if prompt == "discard":
            return self._discard(view, legal)
        trades = msg.get("trades") or {}
        if prompt == "answer_offer":
            choice = self.policy.act(view)
            if "counter" in trades:
                choice = self.policy.counter_reply(view, choice)
            if choice.kind == "COUNTER_TRADE":
                offer = view.context.offer
                if choice.offer_id != offer.offer_id or choice.partner != offer.proposer:
                    raise ValueError("V11 counter does not address the live owner")
                # Open Seat prices use the buyer's direction on both quotes and counters.
                self.counts["counter_requests"] += 1
                return ["counter", {"give": card_object(choice.receive), "get": card_object(choice.give)}]
            return menu[choice]
        offered = trades.get("offer")
        if prompt == "main" and offered is not None and can_shop(view):
            history = self.market.history_for(view)
            if offered["left"] is not None:
                history = replace(history, remaining=min(history.remaining, offered["left"]))
            terms = self.policy.propose_quote(view, history) if history.remaining else None
            if terms is not None:
                if not terms.audience or not set(terms.audience) <= set(offered["to"]):
                    raise ValueError("V11 offered to an ineligible seat")
                self.pending_post = (msg["n"], view, terms)
                return ["offer", {"to": list(terms.audience), "give": card_object(terms.give),
                                  "get": card_object(terms.receive)}]
        return menu[self.policy.act(view)]


def run(incoming, outgoing, *, policy_factory=dynamic_v11_player):
    session = None
    for line in incoming:
        msg = json.loads(line)
        kind = msg["type"]
        try:
            if kind == "handshake":
                if (msg.get("protocol"), msg.get("version")) != ("osp", 2):
                    raise UnsupportedRules("V11 tabletop requires Open Seat Protocol v2")
                reply = {"type": "handshake", "protocol": "osp", "version": 2,
                         "name": f"colonist-rl-{V11_COUNTER_INCUMBENT}", "rulesets": ["standard"],
                         "observe": True, "needs": "view", "lean": False}
            elif kind == "before":
                session = V11Table(msg, policy_factory())
                reply = {"type": "ready", "game_id": session.game_id}
            elif session is None or session.game_id != msg["game_id"]:
                raise ValueError("Packet does not belong to V11's active game")
            elif kind == "step":
                session.step(msg)
                continue
            elif kind == "decide":
                start = time.perf_counter()
                action = session.decide(msg)
                session.timings.append((time.perf_counter() - start) * 1000)
                reply = {"type": "decide", "game_id": session.game_id, "n": msg["n"], "action": action}
            elif kind in {"after", "failure"}:
                print(json.dumps({"type": "v11-tabletop-stats", "game_id": session.game_id,
                                  "seat": session.seat, "finished": kind == "after",
                                  "decisions": len(session.timings), **session.counts}),
                      file=sys.stderr, flush=True)
                session = None
                continue
            else:
                raise ValueError(f"unexpected protocol message {kind!r}")
        except (KeyError, AttributeError, TypeError, ValueError, RuntimeError) as error:
            reply = {"type": "failure", "game_id": msg.get("game_id"), "n": msg.get("n"),
                     "code": "unsupported" if isinstance(error, UnsupportedRules) else "internal",
                     "message": f"{kind}: {type(error).__name__}: {error}"}
            print(json.dumps(reply), file=outgoing, flush=True)
            return 1
        print(json.dumps(reply, separators=(",", ":")), file=outgoing, flush=True)
    return 0
