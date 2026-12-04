"""Compare a three-offer focal player with four archived all-V9 controls."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import torch

from colonist_rl.e2e_game import EndToEndGame, legal_offers
from colonist_rl.e2e_v9 import v9_policy_class, verify_v9_release

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "e2e-v9" / "baseline-v9.json"
BOARDS = tuple((483100000 + i, i) for i in range(4))
PURCHASES = {"BUILD_SETTLEMENT", "BUILD_CITY", "BUILD_ROAD", "BUY_DEVELOPMENT_CARD"}


class RepeatOffers(EndToEndGame):
    """Expose extra directed offers on the focal player's active turn only."""

    def __init__(self, board, seat):
        super().__init__(board, chance_seed=board * 4 + seat)
        self.seat = seat
        self.submissions = Counter()

    def decision(self):
        if (
            self._offers is None
            and self._last_offer_turn == self.turns
            and self._view.player_id == self.seat
            and self.submissions[self.turns] < 3
        ):
            self._offers = legal_offers(self._view)
        return super().decision()

    def step(self, index):
        view, _ = self.decision()
        submitted = index >= len(view.legal_actions) and view.player_id == self.seat
        turn = self.turns
        super().step(index)
        if submitted:
            self.submissions[turn] += 1


class Requote:
    """Ask stock V9 for fresh terms, skipping partners who refused this turn."""

    def __init__(self, policy):
        self.policy = policy
        self.act = policy.act
        self.declined = defaultdict(set)

    def propose(self, view):
        excluded = self.declined[view.context.turn_number]
        if excluded:
            eligible = tuple(p for p in view.context.eligible_partners if p not in excluded)
            view = replace(view, context=replace(view.context, eligible_partners=eligible))
        return self.policy.propose(view)


def purchase_kinds(view):
    return sorted({a.kind for a in view.legal_actions} & PURCHASES)


def play(job):
    board, seat, arm = job
    torch.set_num_threads(1)
    stock = v9_policy_class()
    chance = board * 4 + seat
    policies = [stock() for _ in range(4)]
    if arm == "repeat":
        game = RepeatOffers(board, seat)
        policies[seat] = Requote(policies[seat])
    else:
        game = EndToEndGame(board, chance_seed=chance)

    initial = game.initial_fingerprints()
    journal = defaultdict(list)
    requests = Counter()
    trace = hashlib.sha256()
    pending = None
    with torch.inference_mode():
        while not game.done:
            view, offers = game.decision()
            actor, turn = view.player_id, game.turns
            idx = game.stock_index(policies[actor])
            n = len(view.legal_actions)
            choice = view.legal_actions[idx] if idx < n else offers[idx - n]
            trace.update(repr((actor, choice)).encode() + b"\n")
            if idx >= n:
                requests[turn] += 1
                allowed = 3 if actor == seat and arm == "repeat" else 1
                if requests[turn] > allowed:
                    raise AssertionError("turn exceeded its proposal budget")
                if actor == seat:
                    pending = {
                        "ordinal": requests[turn],
                        "recipient": choice.recipient,
                        "give": choice.give,
                        "receive": choice.receive,
                        "hand_before": view.hand,
                        "purchases_before": purchase_kinds(view),
                    }
            elif actor == seat and choice.kind in PURCHASES and view.context.kind == "PLAY_TURN":
                journal[turn].append({"purchase": choice.kind})
            game.step(idx)
            if view.context.kind == "TRADE_RESPONSE" and view.context.offer.proposer == seat:
                offer = view.context.offer
                accepted = choice.kind == "ACCEPT_TRADE"
                if pending is None or (
                    pending["recipient"],
                    pending["give"],
                    pending["receive"],
                ) != (actor, offer.give, offer.receive):
                    raise AssertionError("reply to a different proposal")
                if not accepted and arm == "repeat":
                    policies[seat].declined[turn].add(actor)
                after, _ = game.decision()
                expected = tuple(
                    h + (r - g if accepted else 0)
                    for h, r, g in zip(pending["hand_before"], offer.receive, offer.give)
                )
                if after.player_id != seat or after.hand != expected:
                    raise AssertionError("transfer differs from the agreed terms")
                pending.update(
                    accepted=accepted, hand_after=after.hand, purchases_after=purchase_kinds(after)
                )
                journal[turn].append(pending)
                pending = None

    if pending is not None or game.truncated:
        raise AssertionError("unfinished game or negotiation")
    quotes = [e for events in journal.values() for e in events if "ordinal" in e]
    second = [e for e in quotes if e["ordinal"] > 1]
    multi = {
        t: events for t, events in journal.items() if any(e.get("ordinal", 0) > 1 for e in events)
    }
    multi_deal = [
        t for t, events in multi.items() if sum(e.get("accepted", False) for e in events) >= 2
    ]
    return {
        **initial,
        "board_seed": board,
        "focal_seat": seat,
        "arm": arm,
        "chance_seed": chance,
        "action_trace_sha256": trace.hexdigest(),
        "turns": game.turns,
        "actions": game.steps,
        "points": list(game.points),
        "winner": game.winner,
        "offers": game.offer_count,
        "completed_trades": game.accept_count,
        "focal_proposals": len(quotes),
        "accepted_focal_proposals": sum(e["accepted"] for e in quotes),
        "followup_proposals": len(second),
        "accepted_followup_proposals": sum(e["accepted"] for e in second),
        "turns_with_multiple_focal_deals": multi_deal,
        "followups_unlocking_purchase_kind": sum(
            e["accepted"] and bool(set(e["purchases_after"]) - set(e["purchases_before"]))
            for e in second
        ),
        "multiple_proposal_journals": multi,
        "_rolls": game.rolls,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    release = verify_v9_release()
    jobs = [(b, s, a) for b, s in BOARDS for a in ("stock", "repeat")]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(play, jobs))
    archive = json.loads(ARCHIVE.read_text())
    old = {(r["board_seed"], r["focal_seat"]): r for r in archive["games"] if r["arm"] == "v9"}
    for stock, repeat in zip(rows[::2], rows[1::2], strict=True):
        original = old[(stock["board_seed"], stock["focal_seat"])]
        for k in (
            "actions",
            "turns",
            "points",
            "winner",
            "offers",
            "completed_trades",
            "chance_seed",
        ):
            if stock[k] != original[k]:
                raise AssertionError(f"control differs from archived {k}")
        for k in ("initial_board_sha256", "initial_deck_sha256"):
            if stock[k] != repeat[k]:
                raise AssertionError("unmatched initial state")
        a, b = dict(stock.pop("_rolls")), dict(repeat.pop("_rolls"))
        shared = sorted(a.keys() & b.keys())
        if not shared or any(a[t] != b[t] for t in shared):
            raise AssertionError("unmatched dice")
        stock["matching_rolls"] = repeat["matching_rolls"] = len(shared)
    if verify_v9_release() != release:
        raise AssertionError("release changed")
    args.output.write_text(json.dumps({"release": release, "games": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
