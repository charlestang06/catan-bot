"""Offline protocol frames for the opt-in V11 worker and its public observer."""

import io
import json
import unittest

from open_seat_v10 import card_object
from test_open_seat_v10 import setup_packet
from v11_tabletop import V11Table, run

from colonist_rl.contracts import Action
from colonist_rl.dynamic_market import QuoteRequest
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy

LUMBER = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
TWO_BRICK = (0, 2, 0, 0, 0)


class Policy:
    choose_partner = staticmethod(DynamicTradePolicy.choose_partner)

    def __init__(self):
        self.posted = []
        self.closed = []
        self.prices = []

    def act(self, view):
        if view.context.offer is not None:
            return Action("REJECT_TRADE", offer_id=view.context.offer.offer_id)
        return Action("END_TURN")

    def counter_reply(self, view, reject):
        assert reject.kind == "REJECT_TRADE"
        assert view.context.offer.proposer == 2
        return Action("COUNTER_TRADE", offer_id=reject.offer_id, partner=2, give=BRICK, receive=LUMBER)

    def propose_quote(self, view, history):
        if history.remaining == 3:
            return QuoteRequest((2, 1), LUMBER, BRICK)
        return None

    def requests_original_review(self, view):
        return False

    def choose_deal(self, view, quote, willing, counters):
        self.prices.append((view, quote, willing, counters))
        return counters[0]

    def observe_own_post(self, view, quote):
        self.posted.append((view, quote))

    def observe_own_settlement(self, quote, deal):
        self.closed.append((quote, deal))


def table():
    before, _, _ = setup_packet()
    before.update(public_practice_observations=True)
    before["ruleset"].update(player_trading="rulebook", bank_shortage="rulebook", offer_limit=None)
    policy = Policy()
    session = V11Table(before, policy)
    state = before["state"]
    session.rolled = True
    for seat, wallet in enumerate((LUMBER, BRICK, TWO_BRICK)):
        session._movement(1, "ROLL", 0, seat, receive=wallet)
        state["players"][seat]["hand_size"] = sum(wallet)
    state["players"][0]["hand"] = card_object(LUMBER)
    state["bank"].update(lumber=18, brick=16)
    state.update(prompt="main", offer=None)
    msg = {"n": 3, "seat": 0, "state": state, "legal": [["end_turn"]],
           "trades": {"offer": {"to": [1, 2, 3], "left": None}}}
    return session, policy, msg


def step(session, n, seat, action):
    session.step({"n": n, "seat": seat, "action": action})


def open_quote(session, msg):
    action = session.decide(msg)
    assert action == ["offer", {"to": [2, 1], "give": {"lumber": 1}, "get": {"brick": 1}}]
    assert session.own_submission is None
    chooser = dict(action[1], **{"from": 0, "to": [1, 2], "answers": {}})
    step(session, 3, 0, ["offer", {k: chooser[k] for k in ["give", "get", "to"]}])
    return chooser


class V11TabletopTest(unittest.TestCase):
    def test_handshake(self):
        incoming = io.StringIO('{"type":"handshake","protocol":"osp","version":2}\n')
        output = io.StringIO()
        self.assertEqual(run(incoming, output, policy_factory=Policy), 0)
        answer = json.loads(output.getvalue())
        self.assertEqual((answer["name"], answer["needs"], answer["observe"], answer["lean"]),
                         ("colonist-rl-v11-posterior-counters", "view", True, False))

    def test_original_keeps_policy_priority_after_clockwise_delivery(self):
        session, policy, msg = table()
        chooser = open_quote(session, msg)
        for n, seat in enumerate((1, 2), start=4):
            step(session, n, seat, ["respond", {"accept": True}])
            chooser["answers"][str(seat)] = "accept"
        msg["state"].update(prompt="pick_partner", offer=chooser)
        legal = [["cancel"], ["confirm", {"partner": 1}], ["confirm", {"partner": 2}]]
        choice = session.decide(dict(msg, n=6, legal=legal))
        self.assertEqual(choice, ["confirm", {"partner": 2}])
        self.assertEqual(policy.prices, [])
        step(session, 6, 0, choice)
        quote, deal = policy.closed[0]
        self.assertEqual(deal, quote.for_seat(2))
        self.assertEqual(session.counts["bought_original"], 1)

    def test_revision_reviews_current_public_view_then_settles_exact_identified_price(self):
        session, policy, msg = table()
        chooser = open_quote(session, msg)
        step(session, 4, 1, ["respond", {"accept": True}])
        revision = {"give": {"lumber": 1}, "get": {"brick": 2}}
        step(session, 5, 2, ["counter", revision])
        chooser.update(answers={"1": "accept", "2": "counter"}, counters={"2": revision})
        msg["state"].update(prompt="pick_partner", offer=chooser)
        legal = [["cancel"], ["confirm", {"partner": 1}], ["confirm", {"partner": 2}]]
        choice = session.decide(dict(msg, n=6, legal=legal))
        self.assertEqual(choice, ["confirm", {"partner": 2}])
        view, quote, willing, reviewed = policy.prices[0]
        self.assertEqual((view.context.version, quote.version, willing, view.bank), (
            6, 6, (1,), (18, 16, 19, 19, 19)
        ))
        self.assertEqual(reviewed[0].for_player(0), (LUMBER, TWO_BRICK))
        step(session, 6, 0, choice)
        self.assertEqual(policy.closed[0][1].offer_id, reviewed[0].offer_id)
        self.assertEqual(policy.closed[0][1].for_player(0), (LUMBER, TWO_BRICK))
        self.assertEqual(session.counts["bought_revised"], 1)

    def test_all_declines_ends_unpaid_without_explicit_cancel_packet(self):
        session, policy, msg = table()
        open_quote(session, msg)
        for n, seat in enumerate((1, 2), start=4):
            step(session, n, seat, ["respond", {"accept": False}])
        self.assertIsNone(policy.closed[0][1])
        self.assertIsNone(session.offer)
        self.assertIsNone(session.own_submission)
        self.assertEqual(session.decide(dict(msg, n=6)), ["end_turn"])

    def test_seller_counter_wire_reverses_only_actual_price_direction(self):
        session, _, msg = table()
        state = msg["state"]
        state["players"][0]["hand"] = {"brick": 1}
        state["players"][2]["hand"] = {"lumber": 1, "brick": 1}
        session = V11Table(self._fresh(), Policy())
        for seat, wallet in enumerate((BRICK, BRICK, (1, 1, 0, 0, 0))):
            session._movement(1, "ROLL", 2, seat, receive=wallet)
        session.rolled = True
        offer = {"from": 2, "to": [0], "give": {"lumber": 1}, "get": {"brick": 2}}
        step(session, 3, 2, ["offer", {k: offer[k] for k in ["to", "give", "get"]}])
        state.update(prompt="answer_offer", offer=offer, on_turn=2)
        reply = session.decide(dict(msg, n=4, legal=[["respond", {"accept": False}]], trades={"counter": {}}))
        self.assertEqual(reply, ["counter", {"give": {"lumber": 1}, "get": {"brick": 1}}])

    @staticmethod
    def _fresh():
        packet, _, _ = setup_packet()
        packet["ruleset"].update(player_trading="rulebook", bank_shortage="rulebook", offer_limit=None)
        packet["public_practice_observations"] = True
        return packet


if __name__ == "__main__":
    unittest.main()
