"""Play the released V10 ladder under Lanzenbrecher's Open Seat Protocol v2."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from collections import Counter, deque
from dataclasses import replace
from pathlib import Path

from colonist_rl.beliefs import BeliefLedger
from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import (
    DEVELOPMENT_CARDS, RESOURCES, ZERO, Action, Building, DecisionContext,
    Observation, PublicPlayer, Road, TradeOffer, VisibleEvent,
)
from colonist_rl.dynamic_market import Quote, TurnLedger
from colonist_rl.dynamic_play import dynamic_v9_player


CARD_NAMES = dict(zip(("lumber", "brick", "wool", "grain", "ore"), RESOURCES, strict=True))
TERRAINS = dict(zip(("FO", "H", "P", "F", "M", "D"), (*RESOURCES, "DESERT"), strict=True))
PORTS = dict(zip(("HRL", "HRB", "HRW", "HRG", "HRO", "HR"), (*RESOURCES, None), strict=True))
PHASES = {
    "setup_settlement": "BUILD_INITIAL_SETTLEMENT", "setup_road": "BUILD_INITIAL_ROAD",
    "roll": "PLAY_TURN", "main": "PLAY_TURN", "road_building": "PLAY_TURN",
    "move_robber": "MOVE_ROBBER", "discard": "DISCARD", "answer_offer": "TRADE_RESPONSE",
}
SIMPLE_MOVES = {
    "roll": "ROLL", "end_turn": "END_TURN", "buy_development": "BUY_DEVELOPMENT_CARD",
    "play_knight": "PLAY_KNIGHT_CARD", "play_road_building": "PLAY_ROAD_BUILDING",
}
DEV_MOVES = {"play_knight", "play_road_building", "play_year_of_plenty", "play_monopoly"}
FORFEIT_FREE_ROADS = {"roll", "build_settlement", "build_city", "buy_development",
                      "bank_trade", "offer", "end_turn"}


def cards(counts):
    return tuple(counts.get(name, 0) for name in CARD_NAMES)


def card_object(vector):
    return {name: int(count) for name, count in zip(CARD_NAMES, vector, strict=True) if count}


class OpenSeatBoard:
    def __init__(self, packet):
        tiles = sorted((t for t in packet["tiles"] if t["tCode"] != "S"),
                       key=lambda t: (t["tile"][1], t["tile"][0]))
        coords = [tuple(t["tile"]) for t in tiles]
        board = BoardSpec.from_hexes(coords, [TERRAINS[t["tCode"]] for t in tiles],
                                     [t.get("rNumber") or 0 for t in tiles])
        self.tiles = {coord: n for n, coord in enumerate(coords)}
        self.nodes = {point: n for n, point in enumerate(board.vertices)}
        self.edges = {edge: n for n, edge in enumerate(board.edges)}
        ports = []
        for port in packet["harbors"]:
            resource = PORTS[port["hCode"]]
            ports.append(Port(board.edges[self.edge(port["path"])], resource,
                              3 if resource is None else 2))
        if (len(self.tiles), len(self.nodes), len(self.edges), len(ports)) != (19, 54, 72, 9):
            raise ValueError("expected a classic four-player board")
        self.spec = replace(board, ports=tuple(sorted(ports, key=lambda p: p.vertices)))

    def vertex(self, intersection):
        # A corner is the barycenter of the three adjacent hex centers, including sea.
        x = sum(2 * q + r for q, r in intersection)
        if len(intersection) != 3 or x % 3:
            raise ValueError(f"invalid SGN intersection {intersection!r}")
        return self.nodes[x // 3, sum(r for _, r in intersection)]

    def edge(self, path):
        return self.edges[tuple(sorted(self.vertex(vertex) for vertex in path))]

    def action(self, move, offer):
        kind, *payload = move
        if kind in SIMPLE_MOVES:
            return Action(SIMPLE_MOVES[kind])
        value = payload[0]
        if kind == "build_road":
            return Action("BUILD_ROAD", target=self.edge(value))
        if kind in {"build_settlement", "build_city"}:
            return Action(kind.upper(), target=self.vertex(value))
        if kind == "move_robber":
            return Action("MOVE_ROBBER", target=self.tiles[tuple(value["hex"])], partner=value["victim"])
        if kind == "play_monopoly":
            return Action("PLAY_MONOPOLY", resource=CARD_NAMES[value])
        if kind == "play_year_of_plenty":
            selected = sorted(CARD_NAMES[r] for r in value)
            return Action("PLAY_YEAR_OF_PLENTY", resource=selected[0],
                          second_resource=selected[1] if len(selected) == 2 else None)
        if kind == "bank_trade":
            return Action("MARITIME_TRADE", give=cards(value["give"]), receive=cards(value["get"]))
        if kind == "respond":
            return Action("ACCEPT_TRADE" if value["accept"] else "REJECT_TRADE", offer_id=offer.offer_id)
        raise ValueError(f"unsupported OSP action {kind!r}")


class Session:
    def __init__(self, message, policy):
        ruleset = message["ruleset"]
        if (message["players"] != 4 or ruleset.get("preset") != "standard"
                or ruleset.get("player_trading", "rulebook") not in {"rulebook", "none"}
                or set(ruleset) - {"preset", "player_trading", "offer_limit", "counteroffers",
                                   "victory_points", "discard_limit", "turn_limit"}):
            raise UnsupportedRules("requires a four-player standard game with rulebook trading")
        state = message["state"]
        if (state["prompt"] != "setup_settlement" or state["on_turn"] != 0
                or any(state["buildings"].values())):
            raise UnsupportedRules("requires the full game history from the first setup placement")
        self.game_id = message["game_id"]
        self.seed = message["seed"]
        self.seat = message["seat"]
        self.board = OpenSeatBoard(message["board"])
        self.board_digest = hashlib.sha256(json.dumps(message["board"], sort_keys=True).encode()).hexdigest()
        self.policy = policy
        self.rules = replace(RulesConfig.standard(4), victory_points=ruleset.get("victory_points", 10),
                             robber_discard_threshold=ruleset.get("discard_limit", 7))
        self.hands = BeliefLedger(player_count=4, seed=self.seed)
        self.market = TurnLedger(max_offers=3)
        self.events = deque(maxlen=64)
        self.buildings = {}
        self.robber = self.board.tiles[tuple(state["robber"])]
        self.bank = list(cards(state["bank"]))
        self.turn = 0
        self.roads = 0
        self.rolled = self.played = False
        self.free_roads = 0
        self.offer = self.own_submission = None
        self.counters = {}
        self.timings = []

    def _movement(self, n, kind, actor, seat, give=ZERO, receive=ZERO, *, bank=True):
        delta = tuple(r - g for g, r in zip(give, receive, strict=True))
        if not any(delta):
            return
        self.hands.apply_delta(seat, delta)
        if bank:
            self.bank = [count - change for count, change in zip(self.bank, delta, strict=True)]
        self.events.append(VisibleEvent(n, kind, actor, seat, give=give, receive=receive))

    def _roll(self, n, actor, dice):
        total = sum(dice)
        self.rolled = True
        self.events.append(VisibleEvent(n, "DICE_ROLL", actor, count=total))
        if total == 7:
            return
        board = self.board.spec
        demand = [[0] * 5 for _ in range(4)]
        for tile in board.tiles:
            if tile.number != total or tile.id == self.robber:
                continue
            resource = RESOURCES.index(tile.resource)
            for vertex in board.tile_vertices[tile.id]:
                if vertex in self.buildings:
                    owner, level = self.buildings[vertex]
                    demand[owner][resource] += level
        for r, available in enumerate(self.bank):
            if sum(hand[r] for hand in demand) > available:
                buyers = [hand for hand in demand if hand[r]]
                for hand in buyers:
                    hand[r] = available if len(buyers) == 1 else 0
        for seat, gained in enumerate(demand):
            self._movement(n, "ROLL", actor, seat, receive=tuple(gained))

    def step(self, message):
        n, actor = message["n"], message["seat"]
        kind, *payload = message["action"]
        value = payload[0] if payload else None
        result = message.get("result") or {}
        if kind in FORFEIT_FREE_ROADS:
            self.free_roads = 0
        if kind == "roll":
            self._roll(n, actor, result["dice"])
        elif kind in {"build_settlement", "build_city"}:
            vertex = self.board.vertex(value)
            self.buildings[vertex] = (actor, 2 if kind == "build_city" else 1)
            if self.roads < 8:
                if self.roads >= 4:
                    adjacent = Counter(tile.resource for tile, vertices in
                                       zip(self.board.spec.tiles, self.board.spec.tile_vertices, strict=True)
                                       if vertex in vertices)
                    self._movement(n, "BUILD_SETTLEMENT", actor, actor,
                                   receive=tuple(adjacent[r] for r in RESOURCES))
            else:
                self._movement(n, kind.upper(), actor, actor, give=PUBLIC_BUILD_COSTS[kind.upper()])
        elif kind == "build_road":
            if self.roads < 8:
                self.roads += 1
            elif self.free_roads:
                self.free_roads -= 1
            else:
                self._movement(n, "BUILD_ROAD", actor, actor, give=PUBLIC_BUILD_COSTS["BUILD_ROAD"])
        elif kind == "buy_development":
            self._movement(n, "BUY_DEVELOPMENT_CARD", actor, actor,
                           give=PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
        elif kind == "bank_trade":
            self._movement(n, "MARITIME_TRADE", actor, actor, cards(value["give"]), cards(value["get"]))
        elif kind == "play_year_of_plenty":
            self._movement(n, "PLAY_YEAR_OF_PLENTY", actor, actor, receive=cards(Counter(value)))
        elif kind == "play_monopoly":
            resource = CARD_NAMES[value]
            for seat, count in result["taken"].items():
                if count:
                    self.hands.transfer(int(seat), actor, count, resource)
                    shift = tuple(count if r == resource else 0 for r in RESOURCES)
                    self.events.append(VisibleEvent(n, "PLAY_MONOPOLY", actor, int(seat), give=shift))
                    self.events.append(VisibleEvent(n, "PLAY_MONOPOLY", actor, actor, receive=shift))
        elif kind == "move_robber":
            self.robber = self.board.tiles[tuple(value["hex"])]
            if result.get("stolen") is not None:
                victim = value["victim"]
                resource = CARD_NAMES[result["stolen"]] if self.seat in {actor, victim} else None
                self.hands.random_draw(victim, actor, resource)
                self.events.append(VisibleEvent(n, "STEAL", actor, victim, resource, 1))
        elif kind == "discard":
            discarded = cards(value)
            self.hands.discard(actor, sum(discarded), discarded if actor == self.seat else None)
            self.bank = [stock + count for stock, count in zip(self.bank, discarded, strict=True)]
            self.events.append(VisibleEvent(n, "DISCARD", actor, count=sum(discarded)))
        elif kind == "offer":
            self.offer = (f"osp-{n}", actor, cards(value["give"]), cards(value["get"]))
            self.counters.clear()
        elif kind == "counter":
            self.counters[actor] = (cards(value["give"]), cards(value["get"]))
        elif kind == "confirm":
            offer_id, buyer, give, receive = self.offer
            partner = value["partner"]
            give, receive = self.counters.get(partner, (give, receive))
            self._movement(n, "ACCEPT_TRADE", buyer, buyer, give, receive, bank=False)
            self._movement(n, "ACCEPT_TRADE", buyer, partner, receive, give, bank=False)
            if buyer == self.seat and self.own_submission is not None:
                _, _, token = self.own_submission
                self.market.settle(token, TradeOffer(offer_id, buyer, partner, give, receive))
            self.offer = self.own_submission = None
        elif kind == "cancel":
            self.offer = self.own_submission = None
        elif kind == "end_turn":
            self.turn += 1
            self.rolled = self.played = False
            self.offer = self.own_submission = None
        declined = kind == "counter" or (kind == "respond" and not value["accept"])
        if self.own_submission is not None and declined:
            _, quote, token = self.own_submission
            self.market.decline(token, actor, quote.give, quote.receive)
        if kind in DEV_MOVES:
            self.played = True
        if kind == "play_road_building":
            self.free_roads = 2

    @staticmethod
    def _discard_menu(hand):
        return tuple(Action("DISCARD_RESOURCE", resource=r) for r, count in zip(RESOURCES, hand) if count)

    def _observation(self, message):
        state, n = message["state"], message["n"]
        prompt, owner = state["prompt"], state["on_turn"]
        if state["current"] != self.seat or message["seat"] != self.seat:
            raise ValueError("decision requested for another seat")
        own = state["players"][self.seat]
        hand = cards(own["hand"])
        public = tuple(PublicPlayer(
            p["seat"], p["public_vp"], p["hand_size"], p["development_size"],
            p["pieces_left"]["roads"], p["pieces_left"]["settlements"], p["pieces_left"]["cities"],
            p["longest_road"], p["played"]["knight"], p["has_longest_road"], p["has_largest_army"],
        ) for p in state["players"])
        if tuple(self.bank) != cards(state["bank"]):
            raise ValueError(f"public resource flows disagree with referee bank at move {n}")
        self.hands.reconcile([p.resource_count for p in public], self.seat, hand)
        offer = None
        if prompt == "answer_offer":
            incoming = state["offer"]
            offer = TradeOffer(self.offer[0], incoming["from"], self.seat,
                               cards(incoming["give"]), cards(incoming["get"]))
        menu = {} if prompt == "discard" else {
            self.board.action(move, offer): move for move in message["legal"]
        }
        context = DecisionContext(
            PHASES[prompt], self.seat, owner, n, self.turn, self.rolled, self.played, offer,
            tuple(p for p in range(4) if p != owner),
            sum(hand) // 2 if prompt == "discard" else 0, state["free_roads"],
        )
        view = Observation(
            self.seat, self.board.spec, self.rules, context, public, hand,
            tuple(own["development"].get(card.lower(), 0) for card in DEVELOPMENT_CARDS),
            tuple(Building(vertex, owner, level) for vertex, (owner, level) in sorted(self.buildings.items())),
            tuple(sorted((Road(self.board.edge(path), seat) for seat, path in state["buildings"]["roads"]),
                         key=lambda road: road.edge)),
            self.robber, self._discard_menu(hand) if prompt == "discard" else tuple(sorted(menu, key=repr)),
            self.hands.summaries(), tuple(self.events), development_cards_remaining=state["bank"]["development"],
        )
        return view, menu

    def _discard(self, view, legal):
        discarded = [0] * 5
        while view.context.discard_remaining:
            index = RESOURCES.index(self.policy.act(view).resource)
            discarded[index] += 1
            hand = tuple(n - int(i == index) for i, n in enumerate(view.hand))
            context = replace(view.context, version=view.context.version + 1,
                              discard_remaining=view.context.discard_remaining - 1)
            view = replace(view, hand=hand, context=context, legal_actions=self._discard_menu(hand))
        choice = ["discard", card_object(discarded)]
        if choice not in legal:
            raise ValueError("discard planner returned a basket outside the referee's legal list")
        return choice

    def decide(self, message):
        legal = message["legal"]
        prompt = message["state"]["prompt"]
        if prompt == "pick_partner":
            view, quote, _ = self.own_submission
            accepts = message["state"]["offer"]["answers"]
            willing = [int(seat) for seat, answer in accepts.items() if answer == "accept"]
            partner = self.policy.choose_partner(view, quote, willing)
            choice = ["cancel"] if partner is None else ["confirm", {"partner": partner}]
            if choice not in legal:
                raise ValueError("partner selection is outside the referee's legal list")
            return choice
        view, menu = self._observation(message)
        if prompt == "discard":
            return self._discard(view, legal)
        offered = (message.get("trades") or {}).get("offer")
        if offered is not None and prompt == "main" and not view.context.free_roads:
            history = self.market.history_for(view)
            if offered["left"] is not None:
                history = replace(history, remaining=min(history.remaining, offered["left"]))
            terms = self.policy.propose_quote(view, history) if history.remaining else None
            if terms is not None:
                if not set(terms.audience) <= set(offered["to"]):
                    raise ValueError("V10 offered to an ineligible seat")
                n = message["n"]
                quote = Quote(f"osp-{n}", n, self.turn, self.seat, terms.audience, terms.give, terms.receive)
                self.own_submission = (view, quote, self.market.submitted(view, terms))
                return ["offer", {"to": list(terms.audience), "give": card_object(terms.give),
                                  "get": card_object(terms.receive)}]
        return menu[self.policy.act(view)]

    def record(self, message, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.seed}-{self.seat}.json"
        path.write_text(json.dumps({**message, "seat": self.seat, "board_sha256": self.board_digest,
                                    "decision_ms": self.timings}) + "\n")


class UnsupportedRules(ValueError):
    pass


def run(incoming, outgoing, *, policy_factory=lambda: dynamic_v9_player("v10-ladder"), receipts=None):
    session = None
    for line in incoming:
        message = json.loads(line)
        kind = message["type"]
        try:
            if kind == "handshake" and (message.get("protocol"), message.get("version")) == ("osp", 2):
                reply = {"type": "handshake", "protocol": "osp", "version": 2,
                         "name": "catan-bot-v10-ladder", "rulesets": ["standard"],
                         "observe": True, "needs": "view", "lean": False}
            elif kind == "handshake":
                raise UnsupportedRules("requires Open Seat Protocol v2")
            elif kind == "before":
                session = Session(message, policy_factory())
                reply = {"type": "ready", "game_id": session.game_id}
            elif kind == "step":
                session.step(message)
                continue
            elif kind == "decide":
                start = time.perf_counter()
                action = session.decide(message)
                session.timings.append((time.perf_counter() - start) * 1000)
                reply = {"type": "decide", "game_id": session.game_id, "n": message["n"], "action": action}
            elif kind in {"after", "failure"}:
                if kind == "after" and receipts is not None:
                    session.record(message, receipts)
                session = None
                continue
            else:
                raise ValueError(f"unexpected protocol message {kind!r}")
        except (KeyError, AttributeError, TypeError, ValueError, RuntimeError) as exc:
            reply = {"type": "failure", "game_id": message.get("game_id"), "n": message.get("n"),
                     "code": "unsupported" if isinstance(exc, UnsupportedRules) else "internal",
                     "message": f"{kind}: {type(exc).__name__}: {exc}"}
            print(json.dumps(reply), flush=True, file=outgoing)
            return 1
        print(json.dumps(reply), flush=True, file=outgoing)
    return 0


if __name__ == "__main__":
    import torch

    torch.set_num_threads(1)
    raise SystemExit(run(sys.stdin, sys.stdout, receipts=os.environ.get("CATAN_BOT_OSP_RECEIPTS", os.environ.get("COLONIST_OSP_RECEIPTS"))))
