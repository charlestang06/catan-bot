"""Collect counterfactual recipient replies at genuine native learned-trade decisions."""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import pickle
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "games"))
import run
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from policy import candidates, features

BOOK = json.loads((HERE.parent / "partner-evaluation/boards.json").read_bytes())["boards"]


def collect(board, info, slot):
    seat = slot["seat"]
    env = run.corrected_game(cache_observations=True)
    start = env.reset(board)
    assert run.layout_hash(start.board) == info["layout"]
    tape = run.Chance(env, slot["chance"])
    policies = {seat: LearnedTradePlanner()}
    specialists = {}
    for i, name in enumerate(slot["clockwise"], 1):
        who = (seat + i) % 4
        policies[who] = PlannerPolicy() if name == "v7" else run.opponent_class()(name)
        if name != "v7":
            specialists[who] = HeuristicPolicy()
    windows, counters, origins = set(), Counter(), []
    pending = None
    for _ in range(10000):
        v = env.observe()
        who, turn = v.player_id, v.context.turn_number
        if run.offer_window(v) and (who, turn) not in windows:
            windows.add((who, turn))
            o = run.propose_goal_trade(v) if who in specialists else policies[who].propose(v)
            if o is not None:
                run.check_choice(v, o)
                if who == seat and o.offer_id.startswith("choice-"):
                    choices = candidates(v, o)
                    rows = []
                    for alt in choices:
                        recipient = alt.recipient
                        src = specialists.get(recipient, policies[recipient])
                        fork, receiver = pickle.loads(pickle.dumps((env, src), protocol=5))
                        response_view = fork.offer_trade(alt)
                        assert response_view.player_id == recipient
                        if recipient in specialists:
                            token = (turn, recipient, response_view.context.kind)
                            receiver.rng.seed(
                                run.seed(slot["chance"], "policy", *token, counters[token])
                            )
                        reply = run.check_choice(response_view, receiver.act(response_view))
                        assert reply.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
                        rows.append(
                            dict(
                                recipient=recipient,
                                features=features(v, alt),
                                can_actually_pay=any(
                                    a.kind == "ACCEPT_TRADE" for a in response_view.legal_actions
                                ),
                                accepted=reply.kind == "ACCEPT_TRADE",
                            )
                        )
                    assert env.observe() == v
                    pending = next(a["accepted"] for a in rows if a["recipient"] == o.recipient)
                    origins.append(
                        dict(
                            turn=turn,
                            original=run.terms(o),
                            rows=rows,
                            observation=observation_to_dict(v),
                        )
                    )
                env.offer_trade(o)
                continue
        policy = policies[who]
        if v.context.offer is not None and who in specialists:
            policy = specialists[who]
            token = turn, who, v.context.kind
            policy.rng.seed(run.seed(slot["chance"], "policy", *token, counters[token]))
            counters[token] += 1
        action = run.check_choice(v, policy.act(v))
        if pending is not None:
            assert v.context.offer and action.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
            assert pending == (action.kind == "ACCEPT_TRADE")
            pending = None
        result = tape.step(env, v, action)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner in range(4)
            env.assert_resource_conservation()
            return dict(board=board, slot=slot, layout=info["layout"], origins=origins)
    raise AssertionError("simulation exceeded action ceiling")


def collect_panel(panel):
    if panel == "smoke":
        board = 199205900
        layout = run.layout_hash(run.corrected_game().reset(board).board)
        assert layout not in {r["layout"] for r in BOOK.values()}
        jobs = [
            (
                board,
                dict(layout=layout),
                dict(
                    seat=0,
                    chance=run.seed(199205993, board, 0),
                    clockwise=["v7", "ore_wheat_sheep", "port"],
                ),
            )
        ]
    else:
        jobs = [(int(b), r, r["slots"][0]) for b, r in BOOK.items() if r["panel"] == panel]
    if panel == "validation":
        coeff = json.loads((HERE / "coefficients.json").read_bytes())
        assert coeff["data_sha256"] == sha256((HERE / "fit.jsonl.gz").read_bytes()).hexdigest()
    raw = bytearray()
    for i, (board, spec, slot) in enumerate(jobs):
        r = collect(board, spec, slot)
        raw.extend(run.encode(r) + b"\n")
        if (i + 1) % 8 == 0:
            print(panel, i + 1, len(jobs), flush=True)
    data = gzip.compress(raw, compresslevel=6, mtime=0)
    dest = HERE / (panel + ".jsonl.gz")
    if dest.exists():
        assert dest.read_bytes() == data
    run.write_file(dest, data)
    print(panel, len(jobs), sha256(data).hexdigest(), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("panel", choices=("smoke", "fit", "validation"))
    collect_panel(cli.parse_args().panel)
