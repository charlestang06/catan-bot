"""Run the released V10 ladder against the pinned AlphaBot in its Rust referee."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter, deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

from colonist_rl.beliefs import BeliefLedger
from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import (
    RESOURCES,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
    TradeOffer,
    VisibleEvent,
)
from colonist_rl.dynamic_market import Quote, TurnLedger
from colonist_rl.dynamic_play import dynamic_v9_player

NAMES = ("WHEAT", "SHEEP", "WOOD", "BRICK", "ORE", "DESERT")
ORDER = tuple(NAMES.index(name) for name in RESOURCES)


def reorder(raw):
    return tuple(raw[i] for i in ORDER)


def unit(index, count=1):
    return tuple(count if NAMES[index] == name else 0 for name in RESOURCES)


class Table:
    def __init__(self, raw, seed, lineup):
        self.board_sha256 = hashlib.sha256(json.dumps(raw, separators=(",", ":")).encode()).hexdigest()
        terrain, numbers, ports, port_nodes, tile_nodes, edges = raw
        coords = [(q, r) for r in range(-2, 3) for q in range(max(-2, -r - 2), min(2, -r + 2) + 1)]
        board = BoardSpec.from_hexes(coords, [NAMES[i] for i in terrain], numbers)
        assert board.tile_vertices == tuple(map(tuple, tile_nodes))
        self.edge = [board.edges.index(tuple(pair)) for pair in edges]
        assert len(set(self.edge)) == len(board.edges) == 72
        self.board = replace(
            board,
            ports=tuple(
                Port(tuple(nodes), NAMES[i - 1] if i else None, 2 if i else 3)
                for nodes, i in zip(port_nodes, ports, strict=True)
            ),
        )
        self.policies = {
            i: dynamic_v9_player("v10-ladder") for i, label in enumerate(lineup) if label == "V"
        }
        self.ledgers = {i: BeliefLedger(player_count=4, seed=seed + i) for i in self.policies}
        self.events = {i: deque(maxlen=64) for i in self.policies}
        self.market = {i: TurnLedger(max_offers=3) for i in self.policies}
        self.submissions = {}
        self.skipped_position = {}
        self.counts = Counter()
        self.trading = [Counter() for _ in lineup]

    def record_trade(self, row, kind, args, actor):
        offer_id = row["offer_id"]
        counts = self.trading[actor]
        entry = self.submissions.get(offer_id)
        if kind == "OFFER_TRADE":
            counts["offers"] += 1
            counts["multi_recipient_offers"] += len(row["audience"]) > 1
        elif kind in ("ACCEPT_TRADE", "REJECT_TRADE") and row["invited"]:
            counts["acceptances" if kind == "ACCEPT_TRADE" else "declines"] += 1
            if entry and kind == "REJECT_TRADE":
                owner, token = entry
                self.market[owner].decline(token, actor, token.terms.give, token.terms.receive)
        elif kind == "CONFIRM_TRADE" and args[0] >= 0:
            recipient = args[0]
            counts["outgoing_deals"] += 1
            self.trading[recipient]["incoming_deals"] += 1
            if entry:
                owner, token = entry
                offer = TradeOffer(str(offer_id), owner, recipient, token.terms.give, token.terms.receive)
                assert self.market[owner].settle(token, offer)
        elif kind == "MARITIME_TRADE":
            counts["bank_trades"] += 1
        if not row["offer_open"]:
            self.submissions.pop(offer_id, None)

    def record(self, row):
        # The referee sees resource movements. Redact hidden discards and thefts
        # separately for each observer before updating their beliefs or history.
        kind, *args = row["event"]
        self.counts[kind] += 1
        actor, seq = row["actor"], row["version"]
        self.record_trade(row, kind, args, actor)
        for seat, ledger in self.ledgers.items():
            history = self.events[seat]
            if kind == "STEAL":
                victim = args[0]
                if victim >= 0:
                    resource = (
                        NAMES[row["delta"][actor].index(1)] if seat in (actor, victim) else None
                    )
                    ledger.random_draw(victim, actor, resource)
                    history.append(VisibleEvent(seq, kind, actor, victim, resource, 1))
            elif kind == "DISCARD_RESOURCE":
                resource = NAMES[args[0]] if seat == actor else None
                ledger.discard(actor, 1, unit(args[0]) if resource else None)
                history.append(VisibleEvent(seq, "DISCARD", actor, resource=resource, count=1))
            else:
                if kind == "ROLL":
                    history.append(VisibleEvent(seq, "DICE_ROLL", actor, count=row["roll"]))
                changes = False
                for target, raw in enumerate(row["delta"]):
                    if any(raw):
                        changes = True
                        d = reorder(raw)
                        ledger.apply_delta(target, d)
                        history.append(
                            VisibleEvent(
                                seq,
                                kind,
                                actor,
                                target,
                                give=tuple(max(0, -v) for v in d),
                                receive=tuple(max(0, v) for v in d),
                            )
                        )
                if not changes:
                    history.append(VisibleEvent(seq, kind, actor))

    def choose(self, row):
        seat = row["seat"]
        policy = self.policies[seat]
        menu = {}
        proposals = {}
        offer = None
        if row["offer"]:
            offer_id, who, give, amount, recv, audience = row["offer"]
            if row["turn_phase"] == "TradeChoose":
                quote = Quote(str(offer_id), row["version"], row["turn"], who,
                              tuple(audience), unit(give, amount), unit(recv))
                willing = {partner: index for index, (_, partner) in enumerate(row["menu"])}
                choice = policy.choose_partner(confirmation_view(seat, row["version"]), quote, willing.keys() - {-1})
                return (willing[-1 if choice is None else choice], -1, [])
            offer = TradeOffer(str(offer_id), who, seat, unit(give, amount), unit(recv))
        for index, (kind, *args) in enumerate(row["menu"]):
            if kind == "OFFER_TRADE":
                give, amount, recv = args
                proposals[unit(give, amount), unit(recv)] = index
                continue
            if kind == "MOVE_ROBBER":
                tile, victims = args
                for partner in victims or [None]:
                    menu[Action(kind, target=tile, partner=partner)] = (index, partner)
                continue
            if kind == "BUILD_ROAD":
                action = Action(kind, target=self.edge[args[0]])
            elif kind in ("BUILD_SETTLEMENT", "BUILD_CITY"):
                action = Action(kind, target=args[0])
            elif kind == "PLAY_YEAR_OF_PLENTY":
                action = Action(kind, resource=NAMES[args[0]], second_resource=NAMES[args[1]])
            elif kind in ("DISCARD_RESOURCE", "PLAY_MONOPOLY"):
                action = Action(kind, resource=NAMES[args[0]])
            elif kind == "MARITIME_TRADE":
                give, recv, amount = args
                action = Action(kind, give=unit(give, amount), receive=unit(recv))
            elif kind in ("ACCEPT_TRADE", "REJECT_TRADE"):
                action = Action(kind, offer_id=offer.offer_id)
            else:
                assert not args, kind
                action = Action(kind)
            menu[action] = (index, None)
        phase = {
            "RobberMove": "MOVE_ROBBER",
            "RobberDiscard": "DISCARD",
            "TradeResponse": "TRADE_RESPONSE",
        }.get(row["turn_phase"], "PLAY_TURN")
        setup = row["phase"].startswith("Setup")
        if setup:
            phase = (
                "BUILD_INITIAL_ROAD"
                if next(iter(menu)).kind == "BUILD_ROAD"
                else "BUILD_INITIAL_SETTLEMENT"
            )
        hand = reorder(row["hand"])
        players = tuple(PublicPlayer(*p) for p in row["players"])
        ledger = self.ledgers[seat]
        ledger.reconcile([p.resource_count for p in players], own_player=seat, own_hand=hand)
        view = Observation(
            seat,
            self.board,
            RulesConfig.standard(),
            DecisionContext(
                phase,
                seat,
                seat if setup else row["owner"],
                row["version"],
                row["turn"],
                row["rolled"],
                row["played"],
                offer,
                tuple(i for i in range(4) if i != seat),
                row["discard"] if phase == "DISCARD" else 0,
                row["free"] if row["turn_phase"] == "RoadBuilding" else 0,
            ),
            players,
            hand,
            tuple(row["dev"][i] for i in (0, 3, 4, 2, 1)),
            tuple(Building(i, v % 4, 1 + v // 4) for i, v in enumerate(row["vertices"]) if v >= 0),
            tuple(
                sorted(
                    (Road(self.edge[i], v) for i, v in enumerate(row["edges"]) if v >= 0),
                    key=lambda r: r.edge,
                )
            ),
            row["robber"],
            tuple(sorted(menu, key=repr)),
            ledger.summaries(),
            tuple(self.events[seat]),
            bank=reorder(row["bank"]),
            development_cards_remaining=row["development_left"],
        )
        if row["turn_phase"] == "Main" and not setup and proposals:
            position = (row["turn"], view.hand, view.development, view.players, view.buildings,
                        view.roads, view.robber_tile, view.bank)
            proposed = None
            if self.skipped_position.get(seat) != position:
                history = self.market[seat].history_for(view)
                proposed = policy.propose_quote(view, history)
            if proposed:
                index = proposals.get((proposed.give, proposed.receive))
                if index is not None:
                    self.submissions[row["version"]] = (seat, self.market[seat].submitted(view, proposed))
                    return (index, -1, proposed.audience)
                self.counts["unrepresentable_proposal"] += 1
                self.trading[seat]["unrepresentable_proposals"] += 1
                self.skipped_position[seat] = position
        index, partner = menu[policy.act(view)]
        return (index, partner if partner is not None else -1, [])


def confirmation_view(seat, version):
    # The released partner selector checks only ownership and the observation version.
    # A full ordinary observation is assembled below for all playing and pricing calls.
    from types import SimpleNamespace

    return SimpleNamespace(player_id=seat, context=SimpleNamespace(version=version))


def play(job):
    binary, net, seed, lineup, max_turns, max_steps = job
    with subprocess.Popen(
        [binary, net, str(seed), lineup, str(max_turns), str(max_steps)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        try:
            for line in proc.stdout:
                row = json.loads(line)
                if "board" in row:
                    table = Table(row["board"], seed, lineup)
                elif "event" in row:
                    table.record(row)
                elif "winner" in row:
                    assert proc.wait() == 0
                    row["winner"] = None if row["winner"] < 0 else row["winner"]
                    return dict(seed=seed, lineup=lineup, **row, actions=dict(table.counts),
                                trading=list(map(dict, table.trading)), board_sha256=table.board_sha256)
                else:
                    print(json.dumps(table.choose(row)), file=proc.stdin, flush=True)
        finally:
            if proc.poll() is None:
                proc.kill()
    raise RuntimeError(f"game exited before recording an outcome: {job}")


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("net", type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    if os.environ.get("PYTHONHASHSEED") != "917406":
        parser.error("set PYTHONHASHSEED=917406")
    for path, expected in ((args.net, manifest["opponent"]["checkpoint_sha256"]),
                           (Path(__file__), manifest["adapter_sha256"]),
                           (Path(__file__).with_name("match.rs"), manifest["referee_adapter_sha256"])):
        if sha256(path) != expected:
            parser.error(f"SHA-256 mismatch for {path}")
    jobs = [
        (args.binary.resolve(), args.net.resolve(), seed, lineup, manifest["max_turns"], manifest["max_steps"])
        for seed in manifest["boards"]
        for lineup in manifest["lineups"]
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        for game in pool.map(play, jobs):
            print(json.dumps(game), flush=True)


if __name__ == "__main__":
    main()
