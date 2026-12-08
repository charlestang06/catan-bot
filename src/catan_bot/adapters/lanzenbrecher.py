"""Seat the local Lanzenbrecher process in the production Catanatron referee."""

from __future__ import annotations

import builtins
import hashlib
import importlib.util
import json
import shlex
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from functools import lru_cache
from itertools import product
from pathlib import Path

from .._environment import setting
from ..contracts import RESOURCES, Action, TradeOffer, resource_vector
from ..dynamic_market import QuoteRequest
from ..dynamic_trade_policy import DynamicTradePolicy
from ..trades import validate_trade_offer

LANZENBRECHER = "lanzenbrecher"
MODEL = "state_value_net-aru1cjq2.onnx"
MODEL_SHA256 = "798e8bce4cfb7ea4cb140be2bff5c41ea6a425b8dd7a179eb2184ea79ed67207"
RESOURCE_NAMES = ("lumber", "brick", "wool", "grain", "ore")
DECIDE_MS = 120_000


def configuration():
    repo = Path(__file__).resolve().parents[3]
    root = Path(setting("CATAN_BOT_LANZENBRECHER_HOME", repo / "runs/lanzenbrecher")).resolve()
    iterations = int(setting("CATAN_BOT_LANZENBRECHER_ITERATIONS", "64"))
    if iterations < 1:
        raise ValueError("CATAN_BOT_LANZENBRECHER_ITERATIONS must be positive")
    if not all(path.is_file() for path in (root / "dotnet/dotnet", root / "worker/OpenSeat.dll",
                                           root / "arena" / MODEL, root / "upstream/Bridges/catanatron/drive.py")):
        raise RuntimeError(f"Lanzenbrecher is missing from {root}. See integrations/lanzenbrecher/README.md.")
    return root, iterations


def identity():
    root, iterations = configuration()
    paths = [root / "arena" / MODEL, root / "dotnet/dotnet",
             *(root / "worker").glob("*.dll"), *(root / "worker").glob("*.json"),
             *(root / "worker/runtimes").glob("osx-arm64/native/*"),
             *(root / "upstream/Bridges/catanatron").glob("osp_*.py"),
             root / "upstream/Bridges/catanatron/drive.py"]
    hashes = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    if hashes[f"arena/{MODEL}"] != MODEL_SHA256:
        raise ValueError("Lanzenbrecher checkpoint differs from the pinned aru1cjq2 model")
    return {"iterations": iterations, "decide_ms": DECIDE_MS, "mode": "cpu-serial-ismcts",
            "protocol": "osp2-truth-mirror", "files": hashes}


@lru_cache(maxsize=1)
def upstream_driver(directory):
    # The upstream scripts use bare sibling imports. Bind those to this installation
    # without reusing an unrelated osp_game or osp_board from the Python process.
    siblings = {}

    def bridge_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name in siblings:
            return siblings[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    for name in ("osp_board", "osp_game", "drive"):
        path = directory / f"{name}.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        module.__dict__["__builtins__"] = dict(vars(builtins), __import__=bridge_import)
        # Use the installed source bytes, including when a stale .pyc exists.
        exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)  # noqa: S102
        siblings[name] = module
    return siblings["drive"]


def _cards(counts):
    return {r: n for r, n in zip(RESOURCE_NAMES, counts, strict=True) if n}


def _offer(proposer, audience, give, receive, answers=None):
    return {"from": proposer, "to": sorted(audience), "give": _cards(give), "get": _cards(receive),
            "answers": {} if answers is None else {str(p): "accept" for p in answers}}


class LanzenTable:
    """Keep the external replicas in step with the one authoritative simulator."""

    worker_label = "Lanzenbrecher"

    def __init__(self, env, seed):
        self.env = env
        self.seed = seed
        self.root, self.iterations = configuration()
        self.osp = upstream_driver(self.root / "upstream/Bridges/catanatron")
        self.encoder = self.osp.Encoder(env.game)
        self.peers = {}
        self.n = 0
        self.discards = Counter()
        self.market_counts = {}

    def seat(self, seat):
        state = self.env.game.state
        board = self.osp.osp_board.board(state.board.map, state.board.robber_coordinate)
        command = shlex.join([
            str(self.root / "dotnet/dotnet"), str(self.root / "worker/OpenSeat.dll"),
            "agent", "--net", str(self.root / "arena" / MODEL), "--provider", "cpu",
            "--threads", "1", "--serial", "--fair", "--iterations", str(self.iterations),
        ])
        log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")  # noqa: SIM115
        agent = None
        try:
            agent = self.osp.OpenSeatAgent(command, log)
            if agent.needs != "truth" or not agent.observe:
                raise RuntimeError("the pinned Lanzenbrecher worker must request its truth mirror and steps")
            game_id = f"{self.seed}-{seat}"
            agent.send({"type": "before", "game_id": game_id, "seat": seat, "players": 4,
                        "seed": (self.seed * 4 + seat) % (2**31), "board": board,
                        "state": self.state(),
                        "ruleset": {"preset": "catanatron", "player_trading": "rulebook",
                                    "offer_limit": None, "counteroffers": False},
                        "budget": {"decide_ms": DECIDE_MS, "game_ms": None, "threads": 1, "gpu": False}})
            ready = agent.receive(60)
            if ready.get("type") != "ready" or ready.get("game_id") != game_id:
                raise RuntimeError(f"Lanzenbrecher refused seat {seat}: {ready.get('message', ready)}")
        except BaseException:
            if agent is not None:
                agent.close(wait=2)
            log.close()
            raise
        self.peers[seat] = (agent, game_id, log, [])
        self.market_counts[seat] = Counter()
        return LanzenPlayer(self, seat)

    def state(self):
        state = self.encoder.state()
        state["offer"] = None
        if self.env.game.state.is_discarding:
            state["prompt"] = "discard"
        return state

    def _allows_generated_action(self, move, trades):
        return trades is not None and len(move) == 2 and move[0] == "offer"

    def ask(self, seat, legal, *, pending=None, picking=False, trades=None):
        """Send one decision frame and validate its reply against the advertised menu."""
        agent, game_id, _, times = self.peers[seat]
        state = self.state()
        if pending is not None:
            state.update(current=seat, prompt="pick_partner" if picking else "answer_offer", offer=pending)
        message = {"type": "decide", "game_id": game_id, "n": self.n, "seat": seat, "legal": legal,
                   "hash": self.osp.state_hash(state), "state": state}
        if trades is not None:
            message["trades"] = trades
        start = time.perf_counter()
        agent.send(message)
        reply = agent.receive(DECIDE_MS / 1000)
        times.append(1000 * (time.perf_counter() - start))
        if (reply.get("type"), reply.get("game_id"), reply.get("n")) != ("decide", game_id, self.n):
            raise RuntimeError(
                f"{self.worker_label} decision failed at move {self.n}: {reply.get('message', reply)}"
            )
        move = reply["action"]
        if move not in legal and not self._allows_generated_action(move, trades):
            raise RuntimeError(f"{self.worker_label} sent an illegal move: {move}")
        return move

    def _step(self, seat, move, result=None, before=None):
        for agent, game_id, _, _ in self.peers.values():
            packet = {"type": "step", "game_id": game_id, "n": self.n, "seat": seat,
                      "action": move, "result": result}
            if before is not None:
                packet["state"] = before
            agent.send(packet)
        self.n += 1

    def ordinary_step(self, before, action):
        seat = before["current"]
        if action.kind == "DISCARD_RESOURCE":
            self.discards[action.resource] += 1
            if seat not in self.env._discard_remaining:
                self._step(seat, ["discard", self.osp.card_set(self.discards.elements())])
                self.discards.clear()
            return
        record = self.env.game.state.action_records[-1]
        move = self.encoder.move(record.action)
        taken = None
        if action.kind == "PLAY_MONOPOLY":
            resource = move[1]
            taken = {str(p["seat"]): p["hand"][resource] for p in before["players"] if p["seat"] != seat}
        self._step(seat, move, self.encoder.result(record, taken), before)

    def deal(self, before, offer):
        # Only the selected trade reaches the simulator. Mirror that exact card transfer.
        terms = _offer(offer.proposer, [offer.recipient], offer.give, offer.receive)
        self._step(offer.proposer, ["offer", {k: terms[k] for k in ("to", "give", "get")}], before=before)
        self._step(offer.recipient, ["respond", {"accept": True}])
        self._step(offer.proposer, ["confirm", {"partner": offer.recipient}])
        for seat, role in ((offer.proposer, "settled_as_proposer"), (offer.recipient, "settled_as_partner")):
            if seat in self.market_counts:
                self.market_counts[seat][role] += 1

    def close(self, winner=None):
        peers, self.peers = self.peers, {}
        reports = {}
        with ExitStack() as logs:
            with ExitStack() as workers:
                for agent, _, log, _ in peers.values():
                    logs.callback(log.close)
                    workers.callback(agent.close, wait=3)
                for agent, game_id, _, _ in peers.values():
                    try:
                        agent.send({"type": "after", "game_id": game_id, "winner": winner,
                                    "vp": self.env._actual_vp(), "truncated": winner is None})
                    except self.osp.AgentFailure:
                        pass
            for seat, (_, _, log, times) in peers.items():
                log.seek(0)
                for line in log:
                    if not line.startswith('{"type":"stats"'):
                        continue
                    try:
                        stats = json.loads(line)
                    except json.JSONDecodeError:
                        # A stopped worker can leave a partial final receipt.
                        continue
                    reports[str(seat)] = {**stats, "decision_ms": times,
                                          "market": dict(self.market_counts[seat])}
        return reports


class LanzenPlayer(DynamicTradePolicy):
    def __init__(self, table, seat):
        self.table = table
        self.seat = seat
        self._ordinary = None
        self._discarded = []

    def _menu(self):
        env = self.table.env
        return [(self.table.encoder.move(a), env._convert(a)) for a in env.game.playable_actions]

    def act(self, view):
        ctx = view.context
        if ctx.kind == "TRADE_RESPONSE":
            offer = ctx.offer
            pending = _offer(offer.proposer, [self.seat], offer.give, offer.receive)
            menu = [(["respond", {"accept": a.kind == "ACCEPT_TRADE"}], a) for a in view.legal_actions]
            move = self.table.ask(self.seat, [m for m, _ in menu], pending=pending)
            self.table.market_counts[self.seat]["replies"] += 1
        elif ctx.kind == "DISCARD":
            if not self._discarded:
                count = ctx.discard_remaining
                options = [["discard", _cards(amounts)]
                           for amounts in product(*(range(min(h, count) + 1) for h in view.hand))
                           if sum(amounts) == count]
                _, terms = self.table.ask(self.seat, options)
                self._discarded = [r for r, name in zip(RESOURCES, RESOURCE_NAMES, strict=True)
                                   for _ in range(terms.get(name, 0))]
            return Action("DISCARD_RESOURCE", resource=self._discarded.pop())
        else:
            menu = self._menu()
            if self._ordinary is not None and self._ordinary[0] == self.table.n:
                _, move = self._ordinary
                self._ordinary = None
            else:
                move = self.table.ask(self.seat, [m for m, _ in menu])
        return next(action for encoded, action in menu if encoded == move)

    def propose_quote(self, view, history):
        legal = [move for move, _ in self._menu()]
        partners = view.context.eligible_partners
        move = self.table.ask(self.seat, legal, trades={"offer": {"to": partners, "left": history.remaining}})
        if move[0] != "offer":
            self._ordinary = self.table.n, move
            return None
        price = move[1]
        give = resource_vector(price["give"].get(r, 0) for r in RESOURCE_NAMES)
        receive = resource_vector(price["get"].get(r, 0) for r in RESOURCE_NAMES)
        audience = tuple(p for p in price["to"] if p in partners and (p, give, receive) not in history.declined)
        if audience and all(validate_trade_offer(TradeOffer("lanzen", self.seat, p, give, receive), view,
                                                 view.context) for p in audience):
            self.table.market_counts[self.seat]["offers"] += 1
            return QuoteRequest(audience, give, receive)
        self._ordinary = self.table.n, self.table.ask(self.seat, legal)
        return None

    def choose_partner(self, view, quote, willing):
        if not willing:
            return None
        legal = [["cancel"], *(["confirm", {"partner": p}] for p in willing)]
        pending = _offer(self.seat, willing, quote.give, quote.receive, answers=willing)
        move = self.table.ask(self.seat, legal, pending=pending, picking=True)
        return None if move[0] == "cancel" else move[1]["partner"]
