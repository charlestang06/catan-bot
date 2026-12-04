"""Pair two focal negotiation policies against three opponents who can all requote."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import torch
from pilot import Requote

from colonist_rl.e2e_game import EndToEndGame, legal_offers
from colonist_rl.e2e_v9 import v9_policy_class, verify_v9_release

BOARD_START = 489670000
BOARDS = [(BOARD_START + i, i % 4) for i in range(8)]
ARMS = ("one", "three")


class SharedTable(EndToEndGame):
    """The engine exposes the same three-offer menu to every player in both arms."""

    def __init__(self, board, chance):
        super().__init__(board, chance_seed=chance)
        self.submissions = Counter()

    def decision(self):
        if (
            self._offers is None
            and self._last_offer_turn == self.turns
            and self.submissions[self.turns] < 3
        ):
            self._offers = legal_offers(self._view)
        return super().decision()

    def step(self, idx):
        view, _ = self.decision()
        turn = self.turns
        proposed = idx >= len(view.legal_actions)
        super().step(idx)
        if proposed:
            self.submissions[turn] += 1
            assert self.submissions[turn] <= 3


class FocalOneOffer(Requote):
    def __init__(self, policy):
        super().__init__(policy)
        self.last_sent = None

    def propose(self, view):
        if self.last_sent == view.context.turn_number:
            return None
        return super().propose(view)


def play(job):
    board, seat, arm = job
    torch.set_num_threads(1)
    stock = v9_policy_class()
    players = [Requote(stock()) for _ in range(4)]
    if arm == "one":
        players[seat] = FocalOneOffer(players[seat].policy)
    chance = board * 4 + seat
    game = SharedTable(board, chance)
    initial = game.initial_fingerprints()
    trace = hashlib.sha256()
    offers = Counter()
    accepts = Counter()
    followups = Counter()
    followup_deals = Counter()
    multi_deals = Counter()
    accepted_this_turn = Counter()
    pending = None
    with torch.inference_mode():
        while not game.done:
            view, options = game.decision()
            turn, actor = game.turns, view.player_id
            idx = game.stock_index(players[actor])
            n = len(view.legal_actions)
            if idx >= n:
                chosen = options[idx - n]
                assert pending is None and chosen.recipient not in players[actor].declined[turn]
                assert actor == view.context.turn_owner
                pending = (chosen, view.hand)
                offers[actor] += 1
                if game.submissions[turn]:
                    followups[actor] += 1
                if actor == seat and arm == "one":
                    assert game.submissions[turn] == 0
                    players[seat].last_sent = turn
            else:
                chosen = view.legal_actions[idx]
            trace.update(repr((actor, chosen)).encode() + b"\n")
            game.step(idx)
            if view.context.kind != "TRADE_RESPONSE":
                assert (pending is not None) == (idx >= n)
                continue
            original, proposer_hand = pending
            offer = view.context.offer
            assert (original.proposer, original.recipient, original.give, original.receive) == (
                offer.proposer,
                actor,
                offer.give,
                offer.receive,
            )
            assert chosen.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
            accepted = chosen.kind == "ACCEPT_TRADE"
            proposer = offer.proposer
            delta = tuple(
                r - g if accepted else 0 for r, g in zip(offer.receive, offer.give, strict=True)
            )
            after, _ = game.decision()
            assert after.player_id == proposer and game.turns == turn
            assert after.hand == tuple(x + d for x, d in zip(proposer_hand, delta, strict=True))
            assert game._env._hand(actor) == tuple(
                x - d for x, d in zip(view.hand, delta, strict=True)
            )
            if accepted:
                accepts[proposer] += 1
                accepted_this_turn[turn] += 1
                multi_deals[proposer] += accepted_this_turn[turn] == 2
                followup_deals[proposer] += game.submissions[turn] > 1
            else:
                players[proposer].declined[turn].add(actor)
            pending = None

    assert pending is None
    assert not game.truncated and game.winner is not None and game.points[game.winner] >= 10
    assert game.offer_count == sum(offers.values()) and game.accept_count == sum(accepts.values())
    return {
        **initial,
        "board_seed": board,
        "chance_seed": chance,
        "focal_seat": seat,
        "arm": arm,
        "winner": game.winner,
        "points": list(game.points),
        "actions": game.steps,
        "turns": game.turns,
        "action_trace_sha256": trace.hexdigest(),
        "offers_by_proposer": [offers[i] for i in range(4)],
        "deals_by_proposer": [accepts[i] for i in range(4)],
        "followups_by_proposer": [followups[i] for i in range(4)],
        "accepted_followups_by_proposer": [followup_deals[i] for i in range(4)],
        "turns_with_multiple_deals_by_proposer": [multi_deals[i] for i in range(4)],
        "_rolls": game.rolls,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    release = verify_v9_release()
    jobs = [(b, s, arm) for b, s in BOARDS for arm in ARMS]
    with ProcessPoolExecutor(args.workers) as pool:
        games = list(pool.map(play, jobs))
    gains = losses = matched_rolls = 0
    for one, three in zip(games[::2], games[1::2], strict=True):
        for key in (
            "board_seed",
            "chance_seed",
            "focal_seat",
            "initial_board_sha256",
            "initial_deck_sha256",
        ):
            assert one[key] == three[key]
        left, right = dict(one.pop("_rolls")), dict(three.pop("_rolls"))
        common = left.keys() & right.keys()
        assert common and all(left[t] == right[t] for t in common)
        matched_rolls += len(common)
        one["matched_rolls"] = three["matched_rolls"] = len(common)
        won_one = one["winner"] == one["focal_seat"]
        won_three = three["winner"] == three["focal_seat"]
        gains += won_three and not won_one
        losses += won_one and not won_three
    assert len({g["initial_board_sha256"] for g in games}) == len(BOARDS)
    assert verify_v9_release() == release
    totals = {}
    for arm in ARMS:
        rows = [g for g in games if g["arm"] == arm]
        totals[arm] = {"focal_wins": sum(g["winner"] == g["focal_seat"] for g in rows)}
        for key in (
            "offers",
            "deals",
            "followups",
            "accepted_followups",
            "turns_with_multiple_deals",
        ):
            per_seat = key + "_by_proposer"
            focal = sum(g[per_seat][g["focal_seat"]] for g in rows)
            totals[arm]["focal_" + key] = focal
            totals[arm]["rival_" + key] = sum(sum(g[per_seat]) for g in rows) - focal
    args.output.write_text(
        json.dumps(
            {
                "design": "Exploratory eight matched boards, one focal seat per board, each focal seat twice. Both arms give all seats the same three directed offer opportunities. Each opponent uses V9 and declines are excluded for the rest of the turn. Only the focal negotiation policy changes its voluntary submission limit from one to three.",
                "release": release,
                "games_per_arm": len(BOARDS),
                "truncations": 0,
                "gains": gains,
                "losses": losses,
                "matched_rolls": matched_rolls,
                "totals": totals,
                "games": games,
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
