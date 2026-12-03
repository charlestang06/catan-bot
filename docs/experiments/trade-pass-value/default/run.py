"""Play each published-v6 policy from a fresh referee through its usual interfaces."""
import argparse
import gzip
import hashlib
import json
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns

from freeze import HERE, OLDER, ROOT, digest, encode, runtime
from bridge import LearnedFallbackPolicy, PassAwarePlanner, pass_planner
from continuations import (Chance, canonical_offer, check_choice, layout_hash, opponent_class,
                           offer_window, seed)
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game

OUT = ROOT / "runs/trade-pass-value/default"
MANIFEST = json.loads((HERE / "boards.json").read_bytes())
REPLICATION = json.loads((HERE / "replication-boards.json").read_bytes())
assert MANIFEST["runtime"] == REPLICATION["runtime"]
BOARDS = MANIFEST["boards"] | REPLICATION["boards"]
PAID = {"BUILD_ROAD","BUILD_SETTLEMENT","BUILD_CITY","BUY_DEVELOPMENT_CARD"}


def source(arm):
    names = [HERE/"run.py", HERE/"bridge.py", HERE/"boards.json", HERE/"replication-boards.json",
             HERE/"protocol.json", HERE/"replication-protocol.json", HERE/"planner-source.tar.gz",
             OLDER/"second-tournament-replay/continuations.py",
             OLDER/"competitive-opening-2026-12-02/hybrid/tools/opening_opponent_pool.py",
             OLDER/"trade-scorer-replay/learned_trade.py", OLDER/"trade-scorer-replay/learned-choice.json"]
    if arm == "pass":
        names += [HERE.parent/"model/pass_model.py", HERE.parent/"model/coefficients.json"]
    return {str(f.relative_to(ROOT)): digest(f) for f in names}


def lock(arm):
    target = HERE / ("pass-lock.json" if arm == "pass" else "control-lock.json")
    files = source(arm)
    if target.exists() and json.loads(target.read_bytes()) != files:
        raise ValueError(f"source lock differs for {arm}")
    target.write_text(json.dumps(files,indent=2,sort_keys=True)+"\n")
    return digest(target)


def checked_lock(arm):
    path = HERE / ("pass-lock.json" if arm == "pass" else "control-lock.json")
    assert source(arm) == json.loads(path.read_bytes())
    assert runtime() == MANIFEST["runtime"]
    return digest(path)


def terms(o):
    return [o.recipient,list(o.give),list(o.receive)] if o else None


def canonical(record):
    return hashlib.sha256(encode(record)).hexdigest()


def simulate(board,slot,arm):
    spec = BOARDS[str(board)]
    seat = slot["seat"]
    env = corrected_game(cache_observations=True)
    start = env.reset(board)
    assert layout_hash(start.board) == spec["layout"]
    tape = Chance(env, slot["chance"])
    policy = {"default":PlannerPolicy,"learned":LearnedFallbackPolicy,"pass":pass_planner}[arm]()
    assert policy.identity == "public-planner-v6" and type(policy).act is PlannerPolicy.act
    if arm == "default":
        assert type(policy) is PlannerPolicy
    ordinary = {seat:policy}
    specialist, replies = set(), {}
    for i,role in enumerate(slot["clockwise"],1):
        p = (seat+i)%4
        if role == "v6":
            ordinary[p] = PlannerPolicy()
        else:
            specialist.add(p)
            ordinary[p] = opponent_class()(role)
            replies[p] = HeuristicPolicy()
    seen = set()
    counts = Counter()
    setup, windows = [], []
    history = hashlib.sha256()
    pending = None
    waiting = None
    snapshots = []
    while True:
        v = env.observe()
        actor,turn = v.player_id,v.context.turn_number
        if offer_window(v) and (turn,actor) not in seen:
            seen.add((turn,actor))
            if actor == seat:
                t = perf_counter_ns()
                offer = policy.propose(v)
                elapsed = (perf_counter_ns()-t)/1e6
                prior = offer if arm == "default" else PlannerPolicy.propose(policy,v)
                if prior:
                    assert terms(prior) == terms(offer), "v6 offer lost"
                considered = policy.considered if arm == "pass" else offer if (offer and not prior) else None
                if arm == "pass":
                    assert terms(considered or prior) == terms(LearnedFallbackPolicy.propose(policy,v)), "learned menu changed"
                w = dict(turn=turn, prefix=history.hexdigest(), sent=terms(offer), fallback=terms(considered),
                         protected=terms(prior), ms=elapsed)
                if considered:
                    check_choice(v,considered)
                    # These facts are diagnostic only; they never enter estimate fitting.
                    w["hand"] = list(v.hand)
                    w["own_points"] = next(p.victory_points for p in v.players if p.player_id == seat)
                    w["recipient_points"] = next(p.victory_points for p in v.players if p.player_id == considered.recipient)
                windows.append(w)
                if arm == "pass" and policy.withheld and not snapshots and (
                    spec["panel"] in ("smoke","pilot") or (board%32==0 and seat==0)):
                    snapshots.append(dict(turn=turn,view=observation_to_dict(v),offer=terms(considered)))
            else:
                offer = propose_goal_trade(v) if actor in specialist else ordinary[actor].propose(v)
            if offer:
                check_choice(v,offer)
                if actor == seat:
                    pending = len(windows)-1
                history.update(encode([turn,actor,"offer",terms(offer)]))
                env.offer_trade(canonical_offer(env,offer))
                continue
        acting = ordinary[actor]
        if v.context.offer is not None and actor in specialist:
            acting = replies[actor]
            token = turn,actor,v.context.kind
            acting.rng.seed(seed(slot["chance"],"policy",*token,counts[token]))
            counts[token] += 1
        action = check_choice(v,acting.act(v))
        if v.context.kind in ("BUILD_INITIAL_SETTLEMENT","BUILD_INITIAL_ROAD"):
            setup.append([actor,action.kind,action.target])
        if waiting is not None:
            w = windows[waiting]
            if turn != w["turn"]:
                waiting = None
            elif actor == seat and action.kind in PAID and not v.context.free_roads:
                w["first_paid"] = action.kind
                waiting = None
        history.update(encode([turn,actor,"act",asdict(action)]))
        result = tape.step(env,v,action)
        if pending is not None:
            w = windows[pending]
            assert v.context.offer and actor == w["sent"][0] and action.kind in ("ACCEPT_TRADE","REJECT_TRADE")
            w["accepted"] = action.kind == "ACCEPT_TRADE"
            if w["accepted"]:
                waiting = pending
            pending = None
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner is not None
            assert len(setup)==16 and tape.rolls
            env.assert_resource_conservation()
            return dict(winner=result.winner,won=result.winner==seat,turns=turn,trace=history.hexdigest(),
                        setup=setup,rolls=tape.rolls,windows=windows,withheld_snapshots=snapshots)


def cache_path(board,seat,arm):
    return OUT / arm / f"{board}-{seat}.json.gz"


def read(path):
    with gzip.open(path,"rt") as stream:
        return json.load(stream)


def play_job(job):
    board,slot,arm = job
    stamp = checked_lock(arm)
    path = cache_path(board,slot["seat"],arm)
    key = dict(board=board,slot=slot,arm=arm,lock=stamp,layout=BOARDS[str(board)]["layout"])
    if path.exists():
        cached = read(path)
        assert {k:cached[k] for k in key} == key
        return
    run = simulate(board,slot,arm)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(gzip.compress(encode(dict(**key,run=run))+b"\n",mtime=0))
    tmp.replace(path)


def go(panels,arms,workers):
    jobs = [(int(b),slot,arm) for b,s in BOARDS.items() if s["panel"] in panels
            for slot in s["slots"] for arm in arms]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(play_job,job) for job in jobs]
        for i,done in enumerate(as_completed(futures),1):
            done.result()
            if i%64==0 or i==len(futures):
                print(f"{i}/{len(futures)} terminal records",flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=["lock-controls","lock-pass","run"])
    parser.add_argument("--panels",nargs="+",choices=["smoke","pilot","confirmation","replication"])
    parser.add_argument("--arms",nargs="+",choices=["default","learned","pass"])
    parser.add_argument("--workers",type=int,default=2)
    args=parser.parse_args()
    if args.operation.startswith("lock"):
        print(lock("pass" if args.operation=="lock-pass" else "default"))
    else:
        if not args.panels or not args.arms:
            parser.error("run requires panels and arms")
        go(args.panels,args.arms,args.workers)
