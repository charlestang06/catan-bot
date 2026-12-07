"""Project the four-seat Practice protocol into the released buyer's public observation."""

from dataclasses import replace

from colonist_rl.compact_prior_ordinary import DEV_EVENTS
from open_seat_v10 import Session, UnsupportedRules, cards

from colonist_rl.contracts import TradeOffer, VisibleEvent
from colonist_rl.dynamic_market import Quote


def seat_state(state, observer):
    """Keep public board and inventory data plus this seat's private cards."""
    players = [
        p if p["seat"] == observer else dict(p, hand=None, development=None, vp=None)
        for p in state["players"]
    ]
    return dict(state, players=players)


class PublicTable(Session):
    def __init__(self, before, policy=None):
        rules = before["ruleset"]
        if (rules.get("player_trading"), rules.get("bank_shortage"), rules.get("offer_limit")) != (
            "rulebook", "rulebook", None
        ) or not before.get("public_practice_observations"):
            raise UnsupportedRules("This player requires finite-bank tabletop Practice with public counteroffers and discards")
        # Session's standard decoder implements the single-claimant shortage payout.
        recognized = {k: rules[k] for k in ("preset", "player_trading", "offer_limit", "victory_points", "discard_limit") if k in rules}
        super().__init__(dict(before, ruleset=recognized, state=seat_state(before["state"], before["seat"])), policy)
        self.special_plays = []
        self.last_roll = None
        self.main_menu = None

    def step(self, msg):
        n, actor = msg["n"], msg["seat"]
        kind, *terms = msg["action"]
        value = terms[0] if terms else None
        result = msg.get("result") or {}
        if kind == "discard":
            # This table publicly declares each *completed* discard basket.
            basket = cards(value)
            self.hands.discard(actor, sum(basket), basket)
            self.bank = [count + delta for count, delta in zip(self.bank, basket, strict=True)]
            self.events.append(VisibleEvent(n, "DISCARD", actor, give=basket, count=sum(basket)))
            return
        if kind == "move_robber" and self.seat not in (actor, value["victim"]) and result.get("stolen") is not None:
            result = {"stolen": "unknown"}
        elif kind == "buy_development" and actor != self.seat:
            result = {}
        super().step({"n": n, "seat": actor, "action": msg["action"], "result": result})
        if kind == "offer":
            self.hands.reveal_minimum(actor, cards(value["give"]))
        elif kind == "counter":
            # The Open Seat wire always orients price baskets to the turn owner.
            self.hands.reveal_minimum(actor, cards(value["get"]))
        elif kind == "respond" and value["accept"]:
            self.hands.reveal_minimum(actor, self.offer[3])
        elif kind == "roll":
            self.last_roll = VisibleEvent(n, "DICE_ROLL", actor, count=sum(result["dice"]))
        elif kind == "end_turn":
            self.last_roll = self.main_menu = None
        if kind.upper() in DEV_EVENTS:
            self.special_plays.append(VisibleEvent(n, kind.upper(), actor))

    def _observation(self, msg):
        state = seat_state(msg["state"], self.seat)
        view, menu = super()._observation(dict(msg, state=state))
        events = list(view.events)
        present = {(e.sequence, e.actor, e.kind) for e in events}
        anchors = self.special_plays if self.last_roll is None else [*self.special_plays, self.last_roll]
        events.extend(e for e in anchors if (e.sequence, e.actor, e.kind) not in present)
        return replace(view, bank=cards(state["bank"]), hand_posterior=self.hands.posterior(),
                       events=tuple(sorted(events, key=lambda e: e.sequence)), legal_move_preset="standard"), menu

    def record_main_menu(self, msg):
        if msg["state"]["prompt"] == "main" and msg["seat"] == self.seat:
            self.main_menu = msg["legal"]

    def prices(self, msg):
        """Rebuild the owner's ordinary position and only those prices still executable."""
        pending = msg["state"]["offer"]
        invitation = self.offer
        if not self.main_menu or not invitation or (pending["from"], cards(pending["give"]), cards(pending["get"])) != invitation[1:]:
            raise ValueError("Buyer menu is missing its original offer or preceding physical menu")
        state = dict(msg["state"], prompt="main", current=self.seat, offer=None)
        view, _ = self._observation(dict(msg, state=state, legal=self.main_menu))
        quote = Quote(invitation[0], view.context.version, view.context.turn_number, self.seat,
                      tuple(pending["to"]), invitation[2], invitation[3])
        willing, counters = [], []
        for seller in quote.audience:
            answer = pending["answers"].get(str(seller))
            if answer == "accept":
                willing.append(seller)
            elif answer == "counter":
                price = pending["counters"][str(seller)]
                give, get = cards(price["give"]), cards(price["get"])
                if self.counters.get(seller) != (give, get):
                    raise ValueError("Live counter differs from the publicly posted price")
                counters.append(TradeOffer(f"{quote.quote_id}-counter-{seller}", seller, self.seat, get, give))
            elif answer not in (None, "decline"):
                raise ValueError("Unrecognized seller reply")
        return view, quote, tuple(willing), tuple(counters)
