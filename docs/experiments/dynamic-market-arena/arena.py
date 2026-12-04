"""Play resumable matched four-seat games with a frozen V9 action and response policy."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib
import json
import os
import random
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import torch

import colonist_rl
from colonist_rl import e2e_game, e2e_v9
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.policy import PlannerPolicy
from colonist_rl.race_action_effects import _key

HERE = Path(__file__).resolve().parent
FIELDS = {
    "v9": ("stock",) * 3,
    "dynamic": ("dynamic",) * 3,
    "tournament": ("tournament",) * 3,
    "mixed": ("stock", "strict", "permissive"),
}
ARMS = ("stock", "dynamic")
PURCHASES = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}
MAX_STEPS = 4000


def assignment(i, board_start, arm):
    field = tuple(FIELDS)[i % 4]
    focal = (i // 4) % 4
    shift = (i // 32) % 3
    roster = [""] * 4
    roster[focal] = arm
    for offset in range(3):
        roster[(focal + 1 + offset) % 4] = FIELDS[field][(offset + shift) % 3]
    board = board_start + i
    profile = ("first_accept", "proposer_selects")[(i // 16) % 2]
    return {
        "index": i,
        "board_seed": board,
        "chance_seed": board * 4 + focal,
        "arm": arm,
        "focal": focal,
        "field": field,
        "roster": roster,
        "profile": profile,
    }


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source(overlay, dynamic):
    release = e2e_v9.verify_v9_release()
    engine = verify_engine_installation()
    hashes = {Path(f).name: sha(f) for f in (__file__, e2e_game.__file__, e2e_v9.__file__)}
    if dynamic:
        for name in ("dynamic_market", "dynamic_trade_policy"):
            hashes[name + ".py"] = sha(overlay / (name + ".py"))
    return {"release": release, "engine": engine, "files": hashes}


def make_players(roster, overlay):
    stock = e2e_v9.v9_policy_class()
    dynamic_seats = {}
    players = []
    if "dynamic" in roster:
        if str(overlay) not in colonist_rl.__path__:
            colonist_rl.__path__.append(str(overlay))
        from colonist_rl.dynamic_trade_policy import DynamicTradePolicy

        for name in ("dynamic_market", "dynamic_trade_policy"):
            loaded = importlib.import_module("colonist_rl." + name)
            if Path(loaded.__file__).resolve() != (overlay / (name + ".py")).resolve():
                raise RuntimeError("dynamic module was loaded from an unexpected directory")
    for seat, role in enumerate(roster):
        if role in ("stock", "dynamic"):
            player = stock()
            if role == "dynamic":
                dynamic_seats[seat] = DynamicTradePolicy(player)
        elif role == "tournament":
            player = HumanTournamentPolicy()
        elif role in ("strict", "permissive"):
            player = PlannerPolicy(exact_trades=role == "strict")
        else:
            raise ValueError(role)
        players.append(player)
    return players, dynamic_seats


def setup_worker():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)


def buying_options(view):
    return {a.kind for a in view.legal_actions if a.kind in PURCHASES}


def eligible(view):
    c = view.context
    return (
        c.kind == "PLAY_TURN"
        and c.actor == c.turn_owner == view.player_id
        and c.has_rolled
        and not c.free_roads
        and not c.discard_remaining
        and c.offer is None
        and c.eligible_partners
        and any(view.hand)
        and any(a.kind == "END_TURN" for a in view.legal_actions)
    )


def respond(view, players):
    reply = players[view.player_id].act(view)
    if reply not in view.legal_actions or reply.kind not in ("ACCEPT_TRADE", "REJECT_TRADE"):
        raise ValueError("responder returned an illegal move")
    return reply


def single_quote(env, offer, players):
    view = env.offer_trade(offer)
    reply = respond(view, players)
    willing = reply.kind == "ACCEPT_TRADE"
    result = env.step(reply)
    return result, [(offer.recipient, willing)], offer.recipient if willing else None


def group_quote(market, view, request, players, policy, seed):
    q = market.post(
        view.player_id, view.context.version, request.audience, request.give, request.receive
    )
    order = list(q.audience)
    random.Random(seed).shuffle(order)
    replies = []
    result = paid = None
    for seat in order:
        reply = respond(market.response_view(q, seat), players)
        willing = reply.kind == "ACCEPT_TRADE"
        replies.append((seat, willing))
        result = market.respond(q, seat, reply)
        if result is not None:
            paid = seat
            break
    if market.active is not None:
        willing = market.willing(q)
        paid = policy.choose_partner(view, q, willing)
        if paid is None:
            market.withdraw(q, view.player_id)
        else:
            result = market.select(q, view.player_id, paid)
    if market.active is not None or (paid is not None and (paid, True) not in replies):
        raise RuntimeError("invalid terminal negotiation")
    return result, replies, paid


def save_atomic(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as compressed:
            compressed.write(json.dumps(row, separators=(",", ":"), sort_keys=True).encode())
    os.replace(name, path)


def path_for(out, job):
    return out / f"{job['index']:04d}-{job['arm']}.json.gz"


def read(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)


def play(job, overlay, expected):
    players, dynamic = make_players(job["roster"], overlay)
    game = e2e_game.EndToEndGame(
        job["board_seed"], chance_seed=job["chance_seed"], max_steps=MAX_STEPS, trading=False
    )
    initial = game.initial_fingerprints()
    env = game._env
    market = None
    if dynamic:
        from colonist_rl.dynamic_market import Market

        market = Market(env, profile=job["profile"], max_offers=3)

    counts = [Counter() for _ in players]
    requests = Counter()
    deals = Counter()
    last_settlement = None
    action_trace = hashlib.sha256()
    journal = []
    times = defaultdict(list)
    highest_version = 0
    with torch.inference_mode():
        while not game.done:
            view = game._view
            actor, turn = view.player_id, view.context.turn_number
            metrics = counts[actor]
            request = None
            if game.steps < MAX_STEPS - 1 and eligible(view):
                is_dynamic = actor in dynamic
                if requests[turn] < (3 if is_dynamic else 1):
                    start = time.perf_counter_ns()
                    if is_dynamic:
                        history = market.history_for(view)
                        if history.remaining != 3 - requests[turn]:
                            raise RuntimeError("proposal budget drift")
                        request = dynamic[actor].propose_quote(view, history)
                    else:
                        request = players[actor].propose(view)
                    if actor == job["focal"]:
                        times["quote"].append(time.perf_counter_ns() - start)
            if request is not None:
                requests[turn] += 1
                ordinal = requests[turn]
                seats = request.audience if is_dynamic else (request.recipient,)
                metrics["offers"] += 1
                metrics["followups"] += ordinal > 1
                metrics["invited"] += len(seats)
                metrics["multi_recipient"] += len(seats) > 1
                metrics["broadcast"] += len(seats) == 3
                metrics["bundle_request"] += sum(request.receive) > 1
                before = buying_options(view)
                if is_dynamic:
                    result, replies, paid = group_quote(
                        market,
                        view,
                        request,
                        players,
                        dynamic[actor],
                        _key(job["chance_seed"], 17, turn, ordinal),
                    )
                else:
                    result, replies, paid = single_quote(env, request, players)
                if result is not None:
                    game._view = result.observation
                    game.winner = result.winner
                    game.truncated = result.truncated
                if game._view.player_id != actor or game.turns != turn:
                    raise RuntimeError("settlement changed the turn owner")
                for recipient, willing in replies:
                    counts[recipient]["incoming_replies"] += 1
                    counts[recipient]["incoming_willing"] += willing
                    metrics["replies"] += 1
                    metrics["willing"] += willing
                expected_hand = tuple(
                    h + (r - g if paid is not None else 0)
                    for h, g, r in zip(view.hand, request.give, request.receive, strict=True)
                )
                if game._view.hand != expected_hand:
                    raise RuntimeError("settlement hand mismatch")
                if paid is not None:
                    extra = buying_options(game._view) - before
                    metrics["deals"] += 1
                    metrics["accepted_followups"] += ordinal > 1
                    metrics["deals_unlocking_purchase"] += bool(extra)
                    counts[paid]["incoming_deals"] += 1
                    deals[turn] += 1
                    metrics["multi_deal_turns"] += deals[turn] == 2
                    last_settlement = (turn, actor)
                else:
                    extra = set()
                entry = [
                    turn,
                    actor,
                    ordinal,
                    list(seats),
                    request.give,
                    request.receive,
                    replies,
                    paid,
                    sorted(extra),
                ]
                journal.append(entry)
                action_trace.update(repr(entry).encode() + b"\n")
                continue

            start = time.perf_counter_ns()
            move = players[actor].act(view)
            if actor == job["focal"]:
                times["ordinary"].append(time.perf_counter_ns() - start)
            if move.kind in PURCHASES:
                metrics[move.kind] += 1
                metrics["purchases"] += 1
                metrics["purchases_after_deal"] += last_settlement == (turn, actor)
            if move.kind == "MARITIME_TRADE":
                metrics["bank_exchanges"] += 1
            last_settlement = None
            action_trace.update(repr((actor, move)).encode() + b"\n")
            game.step(view.legal_actions.index(move))
            if game.steps <= highest_version:
                raise RuntimeError("ordinary move did not advance the state")
            highest_version = game.steps

    if game.winner is not None and game.points[game.winner] < 10:
        raise RuntimeError("unverified winner")
    env.assert_resource_conservation()
    timing = {}
    for category, durations in times.items():
        durations.sort()
        timing[category] = {
            "calls": len(durations),
            "total_ns": sum(durations),
            "p50_ns": durations[len(durations) // 2],
            "p95_ns": durations[min(len(durations) - 1, len(durations) * 95 // 100)],
        }
    return {
        **job,
        **initial,
        "source": expected,
        "points": list(game.points),
        "winner": game.winner,
        "censored": game.truncated,
        "versions": game.steps,
        "turns": game.turns,
        "rolls": game.rolls,
        "focal_timing": timing,
        "seats": list(map(dict, counts)),
        "quote_journal": journal,
        "action_trace_sha256": action_trace.hexdigest(),
    }


def work(job, overlay, expected, out):
    if source(overlay, "dynamic" in job["roster"]) != expected:
        raise RuntimeError("worker source mismatch")
    row = play(job, overlay, expected)
    if source(overlay, "dynamic" in job["roster"]) != expected:
        raise RuntimeError("source changed during game")
    save_atomic(path_for(out, job), row)
    return job["index"], job["arm"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board-start", type=int, default=497620000)
    parser.add_argument("--boards", type=int, default=512)
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--stop-index", type=int)
    parser.add_argument("--fields", nargs="+", choices=FIELDS, default=list(FIELDS))
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--overlay", type=Path, default=HERE.parents[2] / "src/colonist_rl")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 <= args.start_index < args.boards or args.workers < 1:
        parser.error("invalid board range or workers")
    overlay = args.overlay.resolve()
    queue = []
    signatures = {}
    for i in range(args.start_index, min(args.boards, args.stop_index or args.boards)):
        for arm in args.arms:
            job = assignment(i, args.board_start, arm)
            if job["field"] not in args.fields:
                continue
            is_dynamic = "dynamic" in job["roster"]
            if is_dynamic not in signatures:
                signatures[is_dynamic] = source(overlay, is_dynamic)
            signature = signatures[is_dynamic]
            path = path_for(args.output, job)
            if path.exists():
                row = read(path)
                if any(row[k] != v for k, v in job.items()) or row["source"] != signature:
                    raise RuntimeError(f"resume job/source mismatch: {path}")
            else:
                queue.append((job, overlay, signature, args.output))
    print(f"Running {len(queue)} scheduled games on {args.workers} workers", flush=True)
    if queue:
        with ProcessPoolExecutor(args.workers, initializer=setup_worker) as pool:
            futures = [pool.submit(work, *item) for item in queue]
            for count, f in enumerate(as_completed(futures), 1):
                f.result()
                if count % 16 == 0 or count == len(queue):
                    print(f"Finished {count}/{len(queue)} in this invocation", flush=True)


if __name__ == "__main__":
    main()
