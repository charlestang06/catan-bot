"""Replay two original games and compare opening prices in their original positions."""

import argparse
import copy
import json
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evaluate
from evaluate import arena

from colonist_rl.contracts import RESOURCES

POSITIONS = ((0, 30), (1, 46))  # Archived board offsets and simulator turn numbers.
CANDIDATE_SHA = "bf2fd27310b9c40f05d9e1053562299e76698b0c375abe609e32422a610dd7c9"
MARKET_SHA = "03ee5899d0778adb6c65f4a543f6da17390d6b226aa66c24fa75af44b804a31e"


def cards(vector):
    return {name.lower(): n for name, n in zip(RESOURCES, vector, strict=True) if n}


def price(quote):
    if quote is None:
        return None
    return {"give": cards(quote.give), "ask": cards(quote.receive), "invite": quote.audience}


def fork(job, market, view, incumbent, players, policy, seed):
    from colonist_rl.negotiated_pricing import NegotiatedPricePolicy

    # The candidate branch owns its own board, ledger, RNG and responder memories.
    branch = copy.deepcopy(market)
    responders = copy.deepcopy(players)
    candidate = NegotiatedPricePolicy(responders[view.player_id])
    observed = branch.game.observe()
    history = branch.history_for(observed)
    if observed != view or history.remaining != 3:
        raise ValueError("expected an unchanged position before the turn's first submission")
    last_slot = copy.deepcopy(candidate).propose_quote(observed, replace(history, remaining=1))
    rounds = []
    for ordinal in range(1, history.remaining + 1):
        quote = candidate.propose_quote(observed, branch.history_for(observed))
        if quote is None:
            break
        before = arena.buying_options(observed)
        arrival = arena._key(job["chance_seed"], 17, observed.context.turn_number, ordinal)
        _, replies, paid = evaluate.ORIGINAL_GROUP(
            branch, observed, quote, responders, candidate, arrival
        )
        observed = branch.game.observe()
        rounds.append(
            {
                **price(quote),
                "replies": replies,
                "seller": paid,
                "hand_after": cards(observed.hand),
                "unlocked": sorted(arena.buying_options(observed) - before),
            }
        )
        if paid is not None:
            break

    # Separately ask the original invitees about every legal one-card payment.
    # Keep copies of their memories even when an earlier alternative was accepted.
    singles = {}
    for i, name in enumerate(RESOURCES):
        if view.hand[i] and not incumbent.receive[i]:
            give = tuple(int(j == i) for j in range(len(RESOURCES)))
            quote = replace(incumbent, give=give)
            seller, replies = evaluate.reference_fill(market, view, quote, players, policy, seed)
            singles[name.lower()] = {"seller": seller, "replies": replies}
    return {
        "board": job["board_seed"],
        "turn": view.context.turn_number,
        "focal_seat": view.player_id,
        "settlement_rule": job["profile"],
        "original_hand": cards(view.hand),
        "incumbent": price(incumbent),
        "one_card_checks_with_original_invitees": singles,
        "candidate_rounds": rounds,
        "candidate_with_one_submission_left": price(last_slot),
    }


def replay(overlay, control, turn, fingerprint):
    job = arena.assignment(control["index"], evaluate.START, "dynamic")
    position = {}

    def handle(market, view, quote, players, policy, seed):
        if (
            view.player_id == job["focal"]
            and view.context.turn_number == turn
            and market.history_for(view).remaining == 3
        ):
            if position:
                raise ValueError("found multiple opening offers for this position")
            position.update(fork(job, market, view, quote, players, policy, seed))
        return evaluate.ORIGINAL_GROUP(market, view, quote, players, policy, seed)

    with patch.object(arena, "group_quote", handle):
        row = arena.play(job, overlay, fingerprint)
    evaluate.check_parity(row, control)
    opening = next(q for q in row["quote_journal"] if q[:3] == [turn, job["focal"], 1])
    position["incumbent"].update(replies=opening[6], seller=opening[7], unlocked=opening[8])
    position["verified_full_control_trace_sha256"] = row["action_trace_sha256"]
    return position


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overlay", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    arena.setup_worker()
    controls = evaluate.controls()
    overlay = args.overlay.resolve()
    sources = evaluate.identity(overlay, controls[0]["source"])
    if (
        sources["candidate_sha256"] != CANDIDATE_SHA
        or sources["runtime"]["files"]["dynamic_market.py"] != MARKET_SHA
    ):
        raise ValueError("expected the frozen negotiated-pricing study overlay")
    result = {
        "control_archive_sha256": sources["control_archive_sha256"],
        "candidate_sha256": CANDIDATE_SHA,
        "market_sha256": MARKET_SHA,
        "release_revision": sources["runtime"]["release"]["revision"],
        "positions": [replay(overlay, controls[i], turn, sources) for i, turn in POSITIONS],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
