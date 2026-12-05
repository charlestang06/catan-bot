"""Adapt the V10 Open Seat player to StacSettlers' unlimited bank and chat trades."""

import os
import sys

import open_seat_v10 as bridge


class StacSession(bridge.Session):
    def __init__(self, message, policy):
        options = message["ruleset"]
        fixed = {"bank_shortage": "unlimited", "robber_victims": "with_cards",
                 "road_building": "forced", "player_trading": "first_accept"}
        if any(options.get(key) != value for key, value in fixed.items()):
            raise bridge.UnsupportedRules(f"Unexpected StacSettlers options: {options!r}")
        normalized = {key: value for key, value in options.items() if key not in fixed}
        normalized["player_trading"] = "rulebook"
        super().__init__({**message, "ruleset": normalized}, policy)

    def _movement(self, *args, **kwargs):
        super()._movement(*args, **{**kwargs, "bank": False})

    def _roll(self, *args):
        # The board has four players, each producing at most 13 cards per roll.
        self.bank = [52] * len(bridge.RESOURCES)
        try:
            super()._roll(*args)
        finally:
            self.bank = [0] * len(bridge.RESOURCES)

    def _observation(self, message):
        state = message["state"]
        self.bank = [0] * len(bridge.RESOURCES)
        previous = self.offer
        if state["prompt"] == "answer_offer":
            offer = state["offer"]
            self.offer = (f'chat-{message["n"]}-{offer["from"]}',)
            state = {**state, "current": self.seat}
        try:
            return super()._observation({**message, "state": state})
        finally:
            self.offer = previous

    def step(self, message):
        kind, *payload = message["action"]
        if kind == "discard" and "unknown" in payload[0]:
            count = payload[0]["unknown"]
            seat = message["seat"]
            self.hands.discard(seat, count, None)
            self.events.append(bridge.VisibleEvent(message["n"], "DISCARD", seat, count=count))
            return
        if kind == "respond" and payload[0]["accept"]:
            # Stac confirms the recorded trade immediately upon acceptance.
            message = {**message, "action": ["confirm", {"partner": message["seat"]}]}
        super().step(message)

    def decide(self, message):
        replies = message.get("benchmark_trade_replies")
        prompt = message["state"]["prompt"]
        if replies is not None and self.own_submission is not None:
            _, offer, token = self.own_submission
            for seat, reply in replies.items():
                if reply == "decline":
                    self.market.decline(token, int(seat), offer.give, offer.receive)
            self.own_submission = None
        if prompt == "pick_partner":
            # The referee confirms original terms at first acceptance. Any remaining
            # candidates are counteroffers, which the released ladder cannot price.
            return ["cancel"]
        return super().decide(message)


if __name__ == "__main__":
    import torch

    torch.set_num_threads(1)
    bridge.Session = StacSession
    raise SystemExit(bridge.run(sys.stdin, sys.stdout, receipts=os.environ.get("COLONIST_OSP_RECEIPTS")))
