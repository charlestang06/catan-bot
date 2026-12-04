"""Replay one archived confirmation game per field and per V9 challenger."""

import argparse
import gzip
import hashlib
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from multiprocessing import get_context
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from confirmation_opponents import make_policy

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.incoming_trade_risk import protect_against_winning_trade
from colonist_rl.planner.v9_presets import V9_PRESETS, v9_policy_type
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape, new_match

FIELDS = {
    "peers": ("v8", "v8", "v8"),
    "tournament": ("human", "human", "human"),
    "trading": ("shopper", "human", "loose"),
    "specialists": ("ore_wheat_sheep", "wood_brick", "port"),
    "novice": ("simple", "greedy", "fallible"),
    "competitive": ("native_vf", "combined", "v8"),
    "v9_peers": ("v9", "v9", "v9"),
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def play_game(seed, seat, arm, rivals, *, events=None):
    driver = new_match(seed, seat, "heuristics")
    actors = {}
    for offset, role in enumerate((arm, *rivals)):
        player = (seat + offset) % 4
        if offset == 0 and role in V9_PRESETS:
            actors[player] = v9_policy_type(role)()
        else:
            actors[player] = make_policy(role, _key(seed, 91740, player), player, driver.env)
    focal = actors[seat]
    tape = ChanceTape(_key(seed, 814706, seat), driver, reuse_observations=True)
    observed = {
        "board": digest(asdict(driver.view.board)),
        "deck": digest(driver.env.game.state.development_listdeck),
        "identity": focal.identity,
    }
    trace = hashlib.sha256()
    counts, moves = Counter(), Counter()
    last_offer = None
    for step in range(1, 7001):
        view = driver.view
        player, ctx = view.player_id, view.context
        propose = getattr(actors[player], "propose", None)
        if (
            propose
            and ctx.kind == "PLAY_TURN"
            and ctx.has_rolled
            and not ctx.free_roads
            and last_offer != ctx.turn_number
        ):
            offer = propose(view)
            if offer is not None:
                last_offer = ctx.turn_number
                counts["offers"] += 1
                counts["focal_offers"] += int(player == seat)
                if events is not None:
                    events.append((ctx.turn_number, player, "PROPOSE_TRADE", repr(offer)))
                trace.update(
                    repr(
                        (ctx.turn_number, player, offer.recipient, offer.give, offer.receive)
                    ).encode()
                )
                view = driver.env.offer_trade(offer)
        player = view.player_id
        action = protect_against_winning_trade(view, actors[player].act(view))
        if action not in view.legal_actions:
            raise ValueError(f"{seed} {arm} illegal action at step {step}: {action}")
        if events is not None:
            events.append((view.context.turn_number, player, view.context.kind, repr(action)))
        if player == seat:
            moves[action.kind] += 1
        if view.context.kind == "TRADE_RESPONSE":
            accepted = action.kind == "ACCEPT_TRADE"
            counts["accepted"] += int(accepted)
            if accepted and seat in (player, view.context.offer.proposer):
                counts["focal_deals"] += 1
        trace.update(repr((player, action)).encode())
        result = tape.step(driver, view, action)
        if result.truncated:
            raise ValueError(f"{seed} {arm} truncated at step {step}")
        if result.terminated:
            break
    else:
        raise ValueError(f"{seed} {arm} exceeded 7000 steps")

    state = driver.env.game.state
    sites = [
        entry.action.value
        for entry in state.action_records
        if entry.action.color == state.colors[seat]
        and entry.action.action_type.name == "BUILD_SETTLEMENT"
    ]
    observed.update(
        winner=result.winner,
        truncated=False,
        points=[driver.env.observe(i).own_victory_points for i in range(4)],
        initial_sites=sites[:2],
        turn=view.context.turn_number,
        steps=step,
        trace=trace.hexdigest(),
        rolls=[list(roll) for roll in tape.rolls],
        counts=dict(counts),
        focal_moves=dict(moves),
        search_counts=dict(focal.search_counts),
        trade_counts=dict(focal.trade_counts),
        plan_counts=dict(getattr(focal, "plan_counts", {})),
    )
    if events is not None:
        observed["learned_counts"] = dict(focal.learned_counts)
        observed["steals_by_turn"] = dict(tape.steals)
    return observed


def replay(expected):
    seed, seat, arm = expected["seed"], expected["seat"], expected["arm"]
    observed = play_game(seed, seat, arm, expected["rivals"])
    step = observed["steps"]
    mismatches = [key for key, value in observed.items() if value != expected[key]]
    if mismatches:
        raise ValueError(
            f"{seed} {arm} {expected['field']} differs on {', '.join(mismatches)} (trace {observed['trace']})"
        )
    return f"{arm:6} {expected['field']:11} seed {seed}  seat {seat}  {step} actions"


def references(with_controls):
    for challenger, first_seed in (("robber", 936160000), ("value", 936180000)):
        results = HERE / "results"
        registered = json.loads((results / f"confirm-{challenger}.json").read_bytes())
        archive = results / f"confirm-{challenger}-games.jsonl.gz"
        raw = gzip.decompress(archive.read_bytes())
        if hashlib.sha256(raw).hexdigest() != registered["raw_sha256"]:
            raise ValueError(f"game record digest mismatch in {archive.name}")
        rows = {(r["index"], r["arm"]): r for r in map(json.loads, raw.splitlines())}
        for number, (field, rivals) in enumerate(FIELDS.items()):
            # Cross all seven fields and four seats before the first lineup rotation.
            seat = number % 4
            index = number + len(FIELDS) * seat
            for arm in (challenger, "v9") if with_controls else (challenger,):
                row = rows[index, arm]
                assignment = (row["seed"], row["seat"], row["field"], tuple(row["rivals"]))
                if assignment != (first_seed + index, seat, field, rivals):
                    raise ValueError(f"invalid recorded assignment for {challenger} {index} {arm}")
                yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--with-controls", action="store_true", help="also replay the 14 paired directed V9 games"
    )
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "0" or sys.flags.hash_randomization:
        parser.error("set PYTHONHASHSEED=0 before starting Python")
    if args.workers < 1:
        parser.error("--workers must be positive")
    verify_engine_installation()
    games = list(references(args.with_controls))
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(
            max_workers=args.workers, initializer=_configure_worker, mp_context=get_context("spawn")
        ) as pool,
    ):
        for message in pool.map(replay, games):
            print(message, flush=True)
    print(
        f"Verified {len(games)} terminal games across {len(FIELDS)} fields, including every action and offer."
    )
