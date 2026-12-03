"""Replay the four excluded controls with only official v6 decision entry points."""

from collections import Counter
from dataclasses import asdict
import hashlib
from freeze import HERE, encode, runtime
from continuations import Chance, canonical_offer, check_choice, offer_window, opponent_class, seed
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game
import gzip
import json


def standalone(board, slot):
    env = corrected_game(cache_observations=True)
    env.reset(board)
    tape = Chance(env, slot["chance"])
    focal = slot["seat"]
    players = {focal: PlannerPolicy()}
    replies = {}
    for i, name in enumerate(slot["clockwise"], 1):
        p = (focal + i) % 4
        if name == "v6":
            players[p] = PlannerPolicy()
        else:
            players[p] = opponent_class()(name)
            replies[p] = HeuristicPolicy()
    offered, seeded = set(), Counter()
    path = hashlib.sha256()
    while True:
        v = env.observe()
        turn, actor = v.context.turn_number, v.player_id
        first = (actor, turn)
        if first not in offered and offer_window(v):
            offered.add(first)
            proposal = propose_goal_trade(v) if actor in replies else players[actor].propose(v)
            if proposal:
                check_choice(v, proposal)
                path.update(
                    encode(
                        [
                            turn,
                            actor,
                            "offer",
                            [proposal.recipient, proposal.give, proposal.receive],
                        ]
                    )
                )
                env.offer_trade(canonical_offer(env, proposal))
                continue
        who = players[actor]
        if actor in replies and v.context.offer:
            who = replies[actor]
            k = (turn, actor, v.context.kind)
            who.rng.seed(seed(slot["chance"], "policy", *k, seeded[k]))
            seeded[k] += 1
        action = check_choice(v, who.act(v))
        path.update(encode([turn, actor, "act", asdict(action)]))
        terminal = tape.step(env, v, action)
        if terminal.terminated:
            return path.hexdigest(), terminal.winner, tape.rolls
        assert not terminal.truncated


if __name__ == "__main__":
    from run import BOARDS, cache_path

    receipts = []
    for b, s in BOARDS.items():
        if s["panel"] != "smoke":
            continue
        for slot in s["slots"]:
            with gzip.open(cache_path(int(b), slot["seat"], "default"), "rt") as f:
                row = json.load(f)["run"]
            trace, win, rolls = standalone(int(b), slot)
            assert (
                trace == row["trace"]
                and win == row["winner"]
                and list(map(list, rolls)) == row["rolls"]
            )
            receipts.append(dict(board=int(b), seat=slot["seat"], trace=trace, rolls=len(rolls)))
    (HERE / "native-smoke.json").write_text(
        json.dumps(dict(runtime=runtime(), replays=receipts), indent=2) + "\n"
    )
    print("Four normal v6 control traces and terminal winners reproduced.")
