"""Play guarded pricing policies from matched native v7 initial states."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import cache
import gzip
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from freeze import EXPERIMENTS, HERE, ROOT, STUDY, encode, layout_hash, runtime, seed, sha, write_file
from continuations import Chance, check_choice, offer_window, opponent_class
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.learned_trade import LearnedTradePlanner
from colonist_rl.planner.priced_trade import protected_priced_trade_decision
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.simulator import corrected_game
from colonist_rl.trades import validate_trade_offer

BOOK = json.loads((HERE / "boards.json").read_bytes())
BOARDS = BOOK["boards"]
OUT = ROOT / "runs/v7-trade-promotion/games"
ARMS = ("default", "learned", "candidate")
PANELS = ("smoke", "development", "pilot", "confirmation")
PAID = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


@cache
def candidate_module():
    sys.path.insert(0, str(STUDY))
    from candidate import policy
    return policy


@cache
def sources(arm):
    assert runtime() == BOOK["native"]
    files = [HERE / "run.py", HERE / "freeze.py", HERE / "boards.json",
             EXPERIMENTS / "second-tournament-replay/continuations.py",
             EXPERIMENTS / "second-tournament-replay/continuation-protocol.json",
             EXPERIMENTS / "competitive-opening-2026-12-02/hybrid/tools/opening_opponent_pool.py"]
    if arm == "candidate":
        module = candidate_module()
        files += [STUDY / "candidate" / f for f in ("policy.py", *getattr(module, "CANDIDATE_FILES", ()))]
    return {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in files}


def lock_path(arm):
    return HERE / ("candidate-lock.json" if arm == "candidate" else "controls-lock.json")


@cache
def checked_lock(arm):
    lock = lock_path(arm).read_bytes()
    assert json.loads(lock) == sources(arm), f"{arm} source changed since freeze"
    return sha(lock)


def seal(arm):
    path = lock_path(arm)
    raw = json.dumps(sources(arm), indent=2, sort_keys=True).encode() + b"\n"
    if path.exists():
        assert raw == path.read_bytes(), f"refusing to replace source lock {path}"
    write_file(path, raw)
    print(checked_lock(arm), flush=True)


def terms(offer):
    return [offer.recipient, list(offer.give), list(offer.receive)] if offer else None


def native(arm):
    classes = {"default": PlannerPolicy, "learned": LearnedTradePlanner}
    cls = candidate_module().CandidatePlanner if arm == "candidate" else classes[arm]
    focal = cls()
    assert cls.act is PlannerPolicy.act and focal.identity == "public-planner-v7"
    assert focal.destination_plan is not None
    return focal


def simulate(board, slot, arm, *, observe_window=None):
    spec = BOARDS[str(board)]
    seat = slot["seat"]
    env = corrected_game(cache_observations=True)
    initial = env.reset(board)
    assert layout_hash(initial.board) == spec["layout"]
    tape = Chance(env, slot["chance"])
    focal = native(arm)
    players, specialists = {seat: focal}, {}
    for relative, role in enumerate(slot["clockwise"], 1):
        player = (seat + relative) % 4
        if role == "v7":
            players[player] = PlannerPolicy()
        else:
            players[player] = opponent_class()(role)
            specialists[player] = HeuristicPolicy()

    seen = set()
    counters = Counter()
    history = hashlib.sha256()
    setup, targets, paid, windows = [], [], [], []
    pending = waiting = None
    for _ in range(10000):
        view = env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if offer_window(view) and (turn, actor) not in seen:
            seen.add((turn, actor))
            if actor == seat:
                tracker = focal.destination_plan
                target, route = tracker.target, list(tracker.route)
                start = perf_counter_ns()
                offer = focal.propose(view)
                elapsed = (perf_counter_ns() - start)/1e6
                protected = offer
                if arm != "default":
                    decision = protected_priced_trade_decision(view, finisher=focal._finisher)
                    protected = decision.offer
                    if protected is not None:
                        assert terms(protected) == terms(offer), "protected terms lost"
                    if decision.blocked_offer is not None:
                        assert offer is None, "protected winning route bypassed"
                    if offer is not None and protected is None:
                        assert immediate_win_action(view) is None and focal._finisher.pending_proof(view) is None
                        assert search_turn_win(view).proof is None, "extra offer interrupted a finish"
                fallback = offer if protected is None else None
                window = dict(turn=turn, prefix=history.hexdigest(), sent=terms(offer),
                              protected=terms(protected), fallback=terms(fallback), ms=elapsed,
                              plan_target=target, plan_route=route)
                if offer:
                    window["offer_id"] = offer.offer_id
                    points = {p.player_id:p.victory_points for p in view.players}
                    window.update(hand=list(view.hand), own_points=points[seat],
                                  recipient_points=points[offer.recipient])
                windows.append(window)
                if observe_window is not None:
                    observe_window(view, focal, window)
            else:
                offer = propose_goal_trade(view) if actor in specialists else players[actor].propose(view)
            if offer:
                assert validate_trade_offer(offer, view, view.context)
                check_choice(view, offer)
                if actor == seat:
                    pending = windows[-1]
                history.update(encode([turn, actor, "offer", terms(offer)]))
                env.offer_trade(offer)
                continue

        policy = players[actor]
        if view.context.offer is not None and actor in specialists:
            policy = specialists[actor]
            token = turn, actor, view.context.kind
            policy.rng.seed(seed(slot["chance"], "policy", *token, counters[token]))
            counters[token] += 1
        action = check_choice(view, policy.act(view))
        if view.context.kind in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            setup.append([actor, action.kind, action.target])
            if actor == seat and view.context.kind == "BUILD_INITIAL_ROAD":
                targets.append([focal.destination_plan.target, list(focal.destination_plan.route)])
        elif actor == seat and action.kind in PAID and not view.context.free_roads:
            paid.append([turn, action.kind, action.target])
            if waiting is not None and waiting["turn"] == turn:
                waiting.update(first_paid=action.kind, first_paid_target=action.target)
                waiting = None
        if waiting is not None and waiting["turn"] != turn:
            waiting = None
        history.update(encode([turn, actor, "act", asdict(action)]))
        result = tape.step(env, view, action)
        if pending is not None:
            assert view.context.offer is not None and actor == pending["sent"][0]
            assert action.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
            pending["accepted"] = action.kind == "ACCEPT_TRADE"
            if pending["accepted"]:
                waiting = pending
            pending = None
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert len(setup) == 16 and len(targets) == 2 and tape.rolls
            env.assert_resource_conservation()
            ended = env.observe(result.winner)
            assert ended.own_victory_points >= ended.rules.victory_points
            first = targets[0][0]
            first_turn = next((t for t,k,v in paid if k == "BUILD_SETTLEMENT" and v == first), None)
            return dict(winner=result.winner, won=result.winner == seat,
                        winner_points=ended.own_victory_points, goal=ended.rules.victory_points,
                        turns=turn, trace=history.hexdigest(), setup=setup, rolls=tape.rolls,
                        opening_targets=targets, first_target=first, first_target_turn=first_turn,
                        paid_builds=paid, windows=windows)
    raise ValueError("native game exceeded step ceiling")


def cache_path(board, seat, arm):
    return OUT / arm / f"{board}-{seat}.json.gz"


def read(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)


def job_key(board, slot, arm):
    return dict(board=board, slot=slot, layout=BOARDS[str(board)]["layout"], arm=arm, lock=checked_lock(arm))


def play(job):
    board, slot, arm = job
    key = job_key(board, slot, arm)
    path = cache_path(board, slot["seat"], arm)
    if path.exists():
        row = read(path)
        assert {k:row[k] for k in key} == key
        return
    run = simulate(board, slot, arm)
    write_file(path, gzip.compress(encode({**key, "run":run}) + b"\n", compresslevel=4, mtime=0))


def assigned(panels):
    for b, spec in BOARDS.items():
        if spec["panel"] in panels:
            for slot in spec["slots"]:
                yield int(b), slot


def run(panels, arms, workers):
    jobs = [(b,s,a) for b,s in assigned(panels) for a in arms]
    for a in arms:
        checked_lock(a)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n, _ in enumerate(pool.map(play, jobs, chunksize=1), 1):
            if n % 96 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} terminal records", flush=True)


def publish(panel):
    records = bytearray()
    for b, slot in assigned([panel]):
        row = dict(board=b, seat=slot["seat"], chance=slot["chance"], clockwise=slot["clockwise"],
                   layout=BOARDS[str(b)]["layout"], locks={}, arms={})
        for arm in ARMS:
            key = job_key(b, slot, arm)
            saved = read(cache_path(b, slot["seat"], arm))
            assert {k:saved[k] for k in key} == key
            row["locks"][arm] = key["lock"]
            row["arms"][arm] = saved["run"]
        records.extend(encode(row) + b"\n")
    out = HERE / panel / "cases.jsonl.gz"
    data = gzip.compress(records, compresslevel=7, mtime=0)
    if out.exists():
        assert out.read_bytes() == data
    write_file(out, data)
    print(f"{panel} archive SHA-256 {sha(data)}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["run", "publish", "seal"])
    parser.add_argument("--panels", nargs="+", choices=PANELS)
    parser.add_argument("--arms", nargs="+", choices=ARMS)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.operation == "seal":
        for a in args.arms:
            seal(a)
    elif args.operation == "run":
        if not args.panels or not args.arms:
            parser.error("run needs --panels and --arms")
        run(args.panels, args.arms, args.workers)
    else:
        for p in args.panels:
            publish(p)
