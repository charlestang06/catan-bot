"""Replay four archived V9 tables and ask each seat about the same price in isolation."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import torch

from colonist_rl.e2e_game import EndToEndGame
from colonist_rl.e2e_v9 import v9_policy_class, verify_v9_release
from colonist_rl.incoming_trade_risk import possible_trade_hands


def backup_order(view, offer):
    """Choose the second invitee before observing any replies."""
    points = {p.player_id: p.victory_points for p in view.players}

    def priority(seat):
        hands = possible_trade_hands(view, seat)
        payable = sum(all(h >= r for h, r in zip(hand, offer.receive)) for hand in hands)
        return (-(payable / len(hands) if hands else 0), points[seat], (seat - offer.proposer) % 4)

    return sorted(set(view.context.eligible_partners) - {offer.recipient}, key=priority)


def play(index):
    torch.set_num_threads(1)
    board = 483100004 + index
    chance = board * 4 + index
    game = EndToEndGame(board, chance_seed=chance)
    policy_type = v9_policy_class()
    policies = [policy_type() for _ in range(4)]
    counts = Counter()
    offers = []
    with torch.inference_mode():
        while not game.done:
            view, _ = game.decision()
            move = game.stock_index(policies[view.player_id])
            if move < len(view.legal_actions):
                game.step(move)
                continue
            _, quote = game._stock_proposal  # Includes the release policy's actual offer ID.
            invited = [quote.recipient, *backup_order(view, quote)]
            assert len(set(invited)) == 3
            willing = []
            for seat in invited:
                branch = deepcopy(game._env)
                reply_view = branch.offer_trade(replace(quote, recipient=seat))
                assert reply_view.player_id == seat
                reply = deepcopy(policies[seat]).act(reply_view)
                assert reply in reply_view.legal_actions
                if reply.kind == "ACCEPT_TRADE":
                    willing.append(seat)
            # Continue only the original trajectory. Check the isolated primary reply
            # against the real recipient, with all its accumulated policy memory.
            game.step(move)
            reply_view, _ = game.decision()
            reply_move = game.stock_index(policies[quote.recipient])
            accepted = reply_view.legal_actions[reply_move].kind == "ACCEPT_TRADE"
            assert accepted == (quote.recipient in willing)
            game.step(reply_move)
            counts["offers"] += 1
            counts["chosen_willing"] += accepted
            counts["chosen_or_backup_willing"] += bool(set(willing).intersection(invited[:2]))
            counts["any_willing"] += bool(willing)
            counts["multiple_willing"] += len(willing) > 1
            offers.append(
                {
                    "turn": view.context.turn_number,
                    "proposer": quote.proposer,
                    "give": quote.give,
                    "receive": quote.receive,
                    "invite_order": invited,
                    "willing": willing,
                }
            )
    assert game.winner is not None and counts["chosen_willing"] == game.accept_count
    return {
        "board_seed": board,
        "chance_seed": chance,
        "focal_seat": index,
        "actions": game.steps,
        "winner": game.winner,
        "points": list(game.points),
        "counts": dict(counts),
        "quotes": offers,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    release = verify_v9_release()
    with ProcessPoolExecutor(args.workers) as pool:
        games = list(pool.map(play, range(4)))
    archive = Path(__file__).resolve().parent.parent / "e2e-v9" / "baseline-v9.json"
    originals = {
        (r["board_seed"], r["focal_seat"]): r
        for r in json.loads(archive.read_text())["games"]
        if r["arm"] == "v9"
    }
    total = Counter()
    for game in games:
        stock = originals[game["board_seed"], game["focal_seat"]]
        assert all(stock[k] == game[k] for k in ("actions", "winner", "points", "chance_seed"))
        assert stock["offers"] == game["counts"]["offers"]
        assert stock["completed_trades"] == game["counts"]["chosen_willing"]
        total.update(game["counts"])
    assert verify_v9_release() == release
    args.output.write_text(
        json.dumps({"release": release, "totals": total, "games": games}, indent=2) + "\n"
    )
