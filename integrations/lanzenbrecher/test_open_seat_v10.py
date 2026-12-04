import io
import json
import unittest

from colonist_rl.board import BoardSpec
from colonist_rl.contracts import Action
from colonist_rl.dynamic_market import QuoteRequest
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy

from open_seat_v10 import CARD_NAMES, PORTS, TERRAINS, Session, card_object, run


def setup_packet():
    board = BoardSpec.standard(12)
    terrain_code = {name: code for code, name in TERRAINS.items()}
    port_code = {name: code for code, name in PORTS.items()}
    adjacent = {point: [] for point in board.vertices}
    for q in range(-3, 4):
        for r in range(-3, 4):
            if max(abs(q), abs(r), abs(q + r)) > 3:
                continue
            for dx, dy in ((0, -2), (1, -1), (1, 1), (0, 2), (-1, 1), (-1, -1)):
                point = (2 * q + r + dx, 3 * r + dy)
                if point in adjacent:
                    adjacent[point].append([q, r])
    nodes = [adjacent[point] for point in board.vertices]
    packet = {
        "type": "before", "game_id": "fixture", "seat": 0, "players": 4, "seed": 5,
        "ruleset": {"preset": "standard", "offer_limit": 10},
        "board": {"tiles": [{"tile": [t.q, t.r], "tCode": terrain_code[t.resource], "rNumber": t.number}
                            for t in board.tiles],
                  "harbors": [{"path": [nodes[v] for v in p.vertices], "hCode": port_code[p.resource]}
                              for p in board.ports]},
        "state": {
            "prompt": "setup_settlement", "current": 0, "on_turn": 0, "free_roads": 0,
            "robber": next([t.q, t.r] for t in board.tiles if t.resource == "DESERT"),
            "buildings": {"roads": [], "settlements": [], "cities": []},
            "bank": {**dict.fromkeys(CARD_NAMES, 19), "development": 25},
            "players": [{"seat": seat, "public_vp": 0, "hand_size": 0, "development_size": 0,
                         "hand": {} if seat == 0 else None, "development": {} if seat == 0 else None,
                         "pieces_left": {"roads": 15, "settlements": 5, "cities": 4},
                         "longest_road": 0, "played": {"knight": 0}, "has_longest_road": False,
                         "has_largest_army": False} for seat in range(4)],
        },
    }
    return packet, board, nodes


class TestOpenSeat(unittest.TestCase):
    def test_handshake_and_setup_geometry(self):
        packet, board, nodes = setup_packet()
        messages = [
            {"type": "handshake", "protocol": "osp", "version": 2}, packet,
            {"type": "decide", "seat": 0, "n": 0, "state": packet["state"],
             "legal": [["build_settlement", node] for node in nodes]},
        ]
        class Policy:
            def act(self, view):
                assert view.context.kind == "BUILD_INITIAL_SETTLEMENT"
                assert len(view.legal_actions) == 54
                assert set(view.board.ports) == set(board.ports)
                return Action("BUILD_SETTLEMENT", target=32)

        stream = io.StringIO()
        self.assertEqual(run(map(json.dumps, messages), stream, policy_factory=Policy), 0)
        hello, ready, move = map(json.loads, stream.getvalue().splitlines())
        self.assertEqual((hello["needs"], hello["observe"], ready["type"]), ("view", True, "ready"))
        self.assertEqual(move["action"], ["build_settlement", nodes[32]])

    def test_trade_keeps_refusals_and_selects_by_policy_audience_order(self):
        class Policy:
            choose_partner = staticmethod(DynamicTradePolicy.choose_partner)

            def propose_quote(self, view, history):
                if history.remaining == 3:
                    return QuoteRequest((2, 1, 3), (1, 0, 0, 0, 0), (0, 1, 0, 0, 0))
                assert history.remaining == 2
                assert len(history.settled) == 1
                assert history.settled[0].recipient == 2
                return None

            def act(self, view):
                return Action("END_TURN")

        packet, _, _ = setup_packet()
        session = Session(packet, Policy())
        lumber, brick = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0)
        for seat, vector in enumerate((lumber, brick, brick)):
            session._movement(15, "ROLL", 0, seat, receive=vector)
        state = packet["state"]
        state.update(prompt="main")
        state["bank"].update(lumber=18, brick=17)
        state["players"][0].update(hand=card_object(lumber), hand_size=1)
        for seat in (1, 2):
            state["players"][seat]["hand_size"] = 1
        session.rolled = True
        decision = {"seat": 0, "n": 17, "state": state, "legal": [["end_turn"]],
                    "trades": {"offer": {"to": [1, 2, 3], "left": 10}}}
        proposal = session.decide(decision)
        session.step({"n": 17, "seat": 0, "action": proposal})
        for seen, seat in enumerate((1, 2), 18):
            session.step({"n": seen, "seat": seat, "action": ["respond", {"accept": True}]})
        session.step({"n": 20, "seat": 3, "action": ["respond", {"accept": False}]})
        view, _, _ = session.own_submission
        self.assertIn((3, lumber, brick), session.market.history_for(view).declined)
        state.update(prompt="pick_partner", offer={"answers": {"1": "accept", "2": "accept", "3": "decline"}})
        confirm = session.decide({**decision, "n": 21, "legal": [["cancel"], ["confirm", {"partner": 2}]]})
        session.step({"n": 21, "seat": 0, "action": confirm})
        state.update(prompt="main", offer=None)
        state["players"][0]["hand"] = card_object(brick)
        self.assertEqual(session.decide({**decision, "n": 22}), ["end_turn"])

    def test_private_discard_does_not_reveal_which_cards_remain(self):
        packet, _, _ = setup_packet()
        session = Session(packet, object())
        session._movement(1, "ROLL", 1, 1, receive=(2, 2, 0, 0, 0))
        session.step({"n": 2, "seat": 1, "action": ["discard", {"lumber": 2}]})
        belief = session.hands.summaries()[1]
        self.assertEqual(belief.lower, (0, 0, 0, 0, 0))
        self.assertFalse(belief.exact)
        self.assertIsNone(session.events[-1].resource)

    def test_roll_forfeits_free_roads_before_subsequent_paid_road(self):
        packet, _, _ = setup_packet()
        session = Session(packet, object())
        session.roads = 8
        session._movement(15, "ROLL", 0, 0, receive=(1, 1, 0, 0, 0))
        for n, action in enumerate((["play_road_building"], ["roll"], ["build_road"]), 16):
            session.step({"n": n, "seat": 0, "action": action, "result": {"dice": [3, 4]}})
        self.assertEqual(session.bank, [19] * 5)
        self.assertEqual(session.events[-1].give, (1, 1, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
