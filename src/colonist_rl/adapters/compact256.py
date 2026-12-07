"""The native V12 player and its production counteroffer transcript."""

from __future__ import annotations

import shlex
import tempfile
import time
from collections import Counter

from ..contracts import Action, resource_vector
from .compact256_runtime import (
    BRIDGE, OFFER_LIMIT, SEARCH_PROFILE, VISITS, WORKER_NAME, _configuration,
    compact_identity, worker_command,
)
from .compact256_warm import open_peer
from .lanzenbrecher import (
    DECIDE_MS, RESOURCE_NAMES, LanzenPlayer, LanzenTable, _cards, _offer, upstream_driver,
)


class CompactTable(LanzenTable):
    def __init__(self, env, seed):
        self.env = env
        self.seed = seed
        self.iterations = VISITS
        self.package = _configuration()
        self.identity = compact_identity(self.package)
        self.command = shlex.join(worker_command(self.package))
        self.osp = upstream_driver(BRIDGE)
        self.encoder = self.osp.Encoder(env.game)
        self.peers = {}
        self.n = 0
        self.discards = Counter()
        self.market_counts = {}
        self._quote = None
        self._pending = None

    def seat(self, seat):
        if type(seat) is not int or seat not in range(4) or seat in self.peers:
            raise ValueError("invalid or already occupied Compact256 seat")
        state = self.env.game.state
        board = self.osp.osp_board.board(state.board.map, state.board.robber_coordinate)
        log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")  # noqa: SIM115
        agent = None
        try:
            agent = open_peer(self.package, self.osp, log, self.command, self.identity["transport"])
            if (agent.name, agent.needs, agent.observe) != (WORKER_NAME, "truth", True):
                raise RuntimeError(f"unexpected Compact256 Open Seat worker {agent.name!r}")
            game_id = f"{self.seed}-{seat}"
            agent.send({
                "type": "before",
                "game_id": game_id,
                "seat": seat,
                "players": 4,
                "seed": (self.seed * 4 + seat) % (2**31),
                "board": board,
                "state": self.state(),
                "ruleset": {
                    "preset": "catanatron",
                    "player_trading": "rulebook",
                    "offer_limit": OFFER_LIMIT,
                    "counteroffers": True,
                },
                "budget": {"decide_ms": DECIDE_MS, "game_ms": None, "threads": 1, "gpu": True},
            })
            ready = agent.receive(60)
            if (ready.get("type"), ready.get("game_id")) != ("ready", game_id):
                raise RuntimeError(f"Compact256 refused seat {seat}: {ready.get('message', ready)}")
        except BaseException:
            if agent is not None:
                agent.close(wait=2)
            log.close()
            raise
        self.peers[seat] = (agent, game_id, log, [])
        self.market_counts[seat] = Counter()
        return CompactPlayer(self, seat)

    def ask(self, seat, legal, *, pending=None, picking=False, trades=None):
        agent, game_id, _, times = self.peers[seat]
        state = self.state()
        if pending is not None:
            state.update(
                current=seat, prompt="pick_partner" if picking else "answer_offer", offer=pending
            )
        message = {
            "type": "decide",
            "game_id": game_id,
            "n": self.n,
            "seat": seat,
            "legal": legal,
            "hash": self.osp.state_hash(state),
            "state": state,
        }
        if trades is not None:
            message["trades"] = trades
        started = time.perf_counter()
        agent.send(message)
        reply = agent.receive(DECIDE_MS / 1000)
        times.append(1000 * (time.perf_counter() - started))
        if (reply.get("type"), reply.get("game_id"), reply.get("n")) != ("decide", game_id, self.n):
            raise RuntimeError(f"Compact256 failed at move {self.n}: {reply.get('message', reply)}")
        move = reply["action"]
        generated = len(move) == 2 and move[0] in (trades or {})
        if move not in legal and not generated:
            raise RuntimeError(f"Compact256 sent an illegal move: {move}")
        return move

    def pending(self, quote_id):
        if self._quote is None or self._quote.quote_id != quote_id:
            raise ValueError("Compact256 has no matching live invitation")
        return self._pending

    def negotiation_open(self, before, group):
        if self._quote is not None:
            raise ValueError("Compact256 already has a live invitation")
        quote = group.quote
        pending = _offer(quote.proposer, quote.audience, quote.give, quote.receive)
        terms = {name: pending[name] for name in ("to", "give", "get")}
        self._step(quote.proposer, ["offer", terms], before=before)
        self._quote = quote
        self._pending = pending

    def negotiation_reply(self, group, seat, reply):
        quote = group.quote
        pending = self.pending(quote.quote_id)
        answers = pending["answers"]
        waiting = set(quote.audience) - {int(answer) for answer in answers}
        if not waiting or seat != min(waiting, key=lambda who: (who - quote.proposer) % 4):
            raise ValueError("Compact256 replies require clockwise order")
        if type(reply) is bool:
            self._step(seat, ["respond", {"accept": reply}])
            answers[str(seat)] = "accept" if reply else "decline"
            return
        _, give, receive = reply
        terms = {"give": _cards(give), "get": _cards(receive)}
        self._step(seat, ["counter", terms])
        answers[str(seat)] = "counter"
        pending.setdefault("counters", {})[str(seat)] = terms

    def negotiation_done(self, _before, group):
        quote = group.quote
        pending = self.pending(quote.quote_id)
        if len(pending["answers"]) != len(quote.audience):
            raise ValueError("Compact256 requires all replies before the invitation closes")
        if group.settlement is not None:
            seller = str(group.paid)
            terms = pending.get("counters", {}).get(seller, pending)
            deal = group.settlement
            if (
                pending["answers"].get(seller) not in {"accept", "counter"}
                or (deal.proposer, deal.recipient) != (quote.proposer, group.paid)
                or (_cards(deal.give), _cards(deal.receive)) != (terms["give"], terms["get"])
            ):
                raise ValueError("Compact256 confirmation differs from the referee's settlement")
            self._step(quote.proposer, ["confirm", {"partner": group.paid}])
            for seat, role in (
                (quote.proposer, "settled_as_proposer"), (group.paid, "settled_as_partner")
            ):
                if seat in self.market_counts:
                    self.market_counts[seat][role] += 1
        elif any(reply != "decline" for reply in pending["answers"].values()):
            self._step(quote.proposer, ["cancel"])
        self._quote = None
        self._pending = None

    def close(self, winner=None):
        game_ids = {str(seat): peer[1] for seat, peer in self.peers.items()}
        reports = super().close(winner)
        if winner is not None and (
            reports.keys() != game_ids.keys()
            or any(r.get("fair") is not True or r.get("lost") is not False
                   for r in reports.values())
        ):
            raise RuntimeError("completed Compact256 game lacks an intact fair worker receipt")
        for seat, report in reports.items():
            if (report.get("game_id") != game_ids[seat] or report.get("seat") != int(seat)
                    or report.get("search") != SEARCH_PROFILE):
                raise RuntimeError("Compact256 search receipt differs from its assigned seat or profile")
            searches = report.get("searches")
            if (type(searches) is not int or searches < 0
                    or report.get("iterations") != VISITS * searches):
                raise RuntimeError("Compact256 search receipt differs from its assigned visits")
            if self.identity["transport"]["mode"] == "warm" and "cpu_seconds" in report:
                report["shared_process_cpu_seconds"] = report.pop("cpu_seconds")
            report["model"] = self.identity
        return reports


class CompactPlayer(LanzenPlayer):
    def act(self, view):
        if view.context.kind != "TRADE_RESPONSE":
            return super().act(view)
        offer = view.context.offer
        if offer is None or offer.recipient != self.seat:
            raise ValueError("Compact256 reply requires an invitation addressed to its seat")
        pending = self.table.pending(offer.offer_id)
        if (
            self.seat not in pending["to"]
            or str(self.seat) in pending["answers"]
            or (offer.proposer, _cards(offer.give), _cards(offer.receive))
            != (pending["from"], pending["give"], pending["get"])
        ):
            raise ValueError("Compact256 reply differs from the live invitation")
        menu = [
            (["respond", {"accept": action.kind == "ACCEPT_TRADE"}], action)
            for action in view.legal_actions
        ]
        move = self.table.ask(
            self.seat, [wire for wire, _ in menu], pending=pending, trades={"counter": {}}
        )
        counts = self.table.market_counts[self.seat]
        counts["replies"] += 1
        if move[0] != "counter":
            return next(action for wire, action in menu if wire == move)
        # Open Seat writes counters from the original buyer's perspective.
        price = move[1]
        if not isinstance(price, dict) or set(price) != {"give", "get"}:
            raise ValueError("Compact256 returned a malformed counteroffer")
        owner_gives, owner_gets = price["give"], price["get"]
        if not all(
            isinstance(cards, dict) and not set(cards).difference(RESOURCE_NAMES)
            for cards in (owner_gives, owner_gets)
        ):
            raise ValueError("Compact256 counteroffer contains an unknown resource")
        give = resource_vector(owner_gets.get(resource, 0) for resource in RESOURCE_NAMES)
        receive = resource_vector(owner_gives.get(resource, 0) for resource in RESOURCE_NAMES)
        if (
            not any(give)
            or not any(receive)
            or any(g and r for g, r in zip(give, receive, strict=True))
            or any(g > held for g, held in zip(give, view.hand, strict=True))
        ):
            raise ValueError("Compact256 counteroffer has invalid or unfunded terms")
        if (give, receive) == (offer.receive, offer.give):
            accept = next((action for _, action in menu if action.kind == "ACCEPT_TRADE"), None)
            if accept is None:
                raise ValueError("Compact256 repeated an unavailable original price")
            return accept
        counts["counters"] += 1
        return Action(
            "COUNTER_TRADE", partner=offer.proposer, give=give, receive=receive,
            offer_id=offer.offer_id,
        )

    def choose_deal(self, view, quote, willing, counters):
        pending = self.table.pending(quote.quote_id)
        if quote.proposer != self.seat or pending["from"] != self.seat:
            raise ValueError("Compact256 can select a deal only as the invitation owner")
        terms = sorted(quote.audience), _cards(quote.give), _cards(quote.receive)
        if terms != (pending["to"], pending["give"], pending["get"]):
            raise ValueError("Compact256 selection differs from the live invitation")
        answers = pending["answers"]
        if any(answers.get(str(seat)) != "accept" for seat in willing):
            raise ValueError("Compact256 original price is missing a live acceptance")
        options = {seat: quote.for_seat(seat) for seat in willing}
        for counter in counters:
            author = str(counter.proposer)
            terms = {"give": _cards(counter.receive), "get": _cards(counter.give)}
            if (
                counter.recipient != self.seat
                or answers.get(author) != "counter"
                or pending.get("counters", {}).get(author) != terms
            ):
                raise ValueError("Compact256 selection menu contains an unrecorded counteroffer")
            if all(count <= held for count, held in zip(counter.receive, view.hand, strict=True)):
                options[counter.proposer] = counter
        if not options:
            return None
        legal = [["cancel"], *(["confirm", {"partner": seat}] for seat in sorted(options))]
        move = self.table.ask(self.seat, legal, pending=pending, picking=True)
        return None if move[0] == "cancel" else options[move[1]["partner"]]

    def choose_partner(self, view, quote, willing):
        deal = self.choose_deal(view, quote, willing, ())
        return None if deal is None else deal.recipient
