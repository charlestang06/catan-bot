"""Matched full games with real hybrid opponents and the production domestic trade dispatcher."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import combinations, product
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import GoalTradePlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _source_digest
from tools.joint_strategy_match import DRAFT_LINEUPS, SETUP_PROMPTS, ChanceTape, new_match
from tools.turn_win_study import _action

DIRECTORY = Path(__file__).resolve().parents[1] / "docs/experiments/hybrid-pricing-default"
PROTOCOL = json.loads((DIRECTORY / "protocol.json").read_text())


def play(board, seat, arm):
    driver = new_match(board, seat, PROTOCOL["table"])
    roles = {n: getattr(policy, "profile", "heuristic") for n, policy in driver.policies.items()}
    assert set(roles.values()) == set(DRAFT_LINEUPS["hybrid"])
    tape = ChanceTape(_key(board, PROTOCOL["chance_domain"], seat), driver, reuse_observations=True)
    actor = GoalTradePlannerPolicy() if arm == "goal" else PlannerPolicy()
    focal = None if arm == "off" else actor
    setup, moves, events, offer_us, action_us = [], [], [], [], []
    pending = None
    while True:
        before = driver.view
        start = perf_counter_ns()
        attempts = len(driver.attempted_turns)
        driver.maybe_offer(focal_policy=focal)
        elapsed = (perf_counter_ns() - start) // 1000
        if before.player_id == seat and len(driver.attempted_turns) != attempts:
            offer_us.append(elapsed)
        view = driver.view
        if view.context.version != before.context.version:
            offer = view.context.offer
            assert offer is not None and view.context.kind == "TRADE_RESPONSE"
            pending = {
                "turn": view.context.turn_number,
                "version": before.context.version,
                "proposer": offer.proposer,
                "recipient": offer.recipient,
                "give": list(offer.give),
                "receive": list(offer.receive),
                "accepted": None,
                "point_builds": [],
            }
            events.append(pending)
        start = perf_counter_ns()
        selected = actor.act(view) if view.player_id == seat else driver.opponent_action()
        elapsed = (perf_counter_ns() - start) // 1000
        if view.player_id == seat:
            action_us.append(elapsed)
        action = _action(view, selected)
        if view.context.kind in SETUP_PROMPTS:
            setup.append([view.player_id, action.kind, action.target])
        if view.context.kind == "TRADE_RESPONSE":
            assert pending and pending["recipient"] == view.player_id
            assert action.kind in ("ACCEPT_TRADE", "REJECT_TRADE")
            pending["accepted"] = action.kind == "ACCEPT_TRADE"
        elif (
            pending
            and pending["accepted"]
            and pending["turn"] == view.context.turn_number
            and pending["proposer"] == view.player_id
            and action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT")
        ):
            pending["point_builds"].append([action.kind, action.target])
        moves.append(view.legal_actions.index(action))
        result = tape.step(driver, view, action)
        if result.terminated or result.truncated:
            break
    assert result.terminated and not result.truncated and result.winner in range(4)
    assert len(setup) == 16 and all(e["accepted"] is not None for e in events)
    sent = [e for e in events if e["proposer"] == seat]
    assert (
        len(sent) == driver.focal_offers
        and sum(e["accepted"] for e in sent) == driver.focal_offers_accepted
    )
    assert arm != "off" or not sent
    return {
        "arm": arm,
        "winner": result.winner,
        "roles": roles,
        "setup": setup,
        "rolls": tape.rolls,
        "moves": moves,
        "offers": events,
        "offer_us": offer_us,
        "action_us": action_us,
    }


def assignment(board, seat):
    rows = {arm: play(board, seat, arm) for arm in PROTOCOL["arms"]}
    for a, b in combinations(rows.values(), 2):
        assert a["roles"] == b["roles"] and a["setup"] == b["setup"]
        assert all(x == y for x, y in zip(a["rolls"], b["rolls"]))
    return {"board": board, "seat": seat, "arms": rows}


def summarize(cases):
    boards = sorted({c["board"] for c in cases})
    assert sorted((c["board"], c["seat"]) for c in cases) == list(
        product(boards, PROTOCOL["seats"])
    )
    arms, pairs = {}, {}
    for arm in PROTOCOL["arms"]:
        counts = Counter()
        recipients = {role: Counter() for role in DRAFT_LINEUPS["hybrid"]}
        action_times, offer_times, seat_wins = [], [], [0] * 4
        for case in cases:
            row, seat = case["arms"][arm], case["seat"]
            won = row["winner"] == seat
            seat_wins[seat] += won
            counts["wins"] += won
            action_times.extend(row["action_us"])
            offer_times.extend(row["offer_us"])
            for e in row["offers"]:
                if e["proposer"] != seat:
                    counts["background_offers"] += 1
                    continue
                role = row["roles"][str(e["recipient"])]
                for counter in (counts, recipients[role]):
                    counter["sent"] += 1
                    counter["accepted"] += e["accepted"]
                    counter["two_card"] += sum(e["give"]) == 2
                    counter["followed_by_point_build"] += bool(e["point_builds"])
        timing = {
            name: [round(float(t) / 1000, 3) for t in np.percentile(times, [50, 95])]
            if times
            else None
            for name, times in (("action_ms", action_times), ("offer_dispatch_ms", offer_times))
        }
        arms[arm] = {**counts, "seat_wins": seat_wins, "recipients": recipients, **timing}
    for candidate, control in (("priced", "off"), ("priced", "goal"), ("goal", "off")):
        deltas, gained, lost, changed = Counter(), 0, 0, 0
        for case in cases:
            a, b = (case["arms"][arm] for arm in (candidate, control))
            d = int(a["winner"] == case["seat"]) - int(b["winner"] == case["seat"])
            deltas[case["board"]] += d
            gained += d > 0
            lost += d < 0
            changed += (a["moves"], a["offers"]) != (b["moves"], b["offers"])
        values = np.array([deltas[board] for board in boards]) * 25.0
        rng = np.random.default_rng(PROTOCOL["chance_domain"])
        ci = np.percentile(rng.choice(values, (20000, len(values))).mean(axis=1), [2.5, 97.5])
        pairs[f"{candidate}-{control}"] = {
            "delta_pp": float(values.mean()),
            "board_95_pp": ci.tolist() if len(boards) > 1 else None,
            "gained": gained,
            "lost": lost,
            "changed_histories": changed,
        }
    return {"boards": len(boards), "games_per_arm": len(cases), "arms": arms, "paired": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("smoke", "panel"))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--cache", type=Path, default=Path("runs/hybrid-pricing-default"))
    parser.add_argument("--verify", action="store_true", help="reanalyze the archived games")
    args = parser.parse_args()
    start = PROTOCOL["panel_board_first"]
    boards = (
        PROTOCOL["smoke_boards"]
        if args.phase == "smoke"
        else range(start, start + PROTOCOL["panel_board_count"])
    )
    keys = list(product(boards, PROTOCOL["seats"]))
    archive = DIRECTORY / f"{args.phase}.jsonl.gz"
    summary_path = DIRECTORY / f"{args.phase}.json"
    if args.verify:
        with gzip.open(archive, "rt") as stream:
            cases = list(map(json.loads, stream))
        assert [(c["board"], c["seat"]) for c in cases] == keys
        saved = json.loads(summary_path.read_text())
        assert saved["archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
        assert saved["results"] == summarize(cases)
        print(f"Verified {len(cases)} triples on {len(boards)} boards.")
        return
    identity = {
        "source": _source_digest(),
        "protocol": hashlib.sha256((DIRECTORY / "protocol.json").read_bytes()).hexdigest(),
        "engine": verify_engine_installation(),
    }
    cache = args.cache / args.phase
    cache.mkdir(parents=True, exist_ok=True)
    manifest = cache / "identity.json"
    if manifest.exists() and json.loads(manifest.read_text()) != identity:
        raise ValueError("Run cache is bound to different sources or protocol")
    manifest.write_text(json.dumps(identity) + "\n")
    paths = {k: cache / f"{k[0]}-{k[1]}.json" for k in keys}
    with ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool:
        futures = {pool.submit(assignment, *k): p for k, p in paths.items() if not p.exists()}
        for future in as_completed(futures):
            path = futures[future]
            tmp = path.with_suffix(".pending")
            tmp.write_text(json.dumps(future.result(), separators=(",", ":")))
            tmp.replace(path)
    cases = [json.loads(p.read_text()) for p in paths.values()]
    assert [(c["board"], c["seat"]) for c in cases] == keys
    with (
        archive.open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as stream,
    ):
        for case in cases:
            stream.write((json.dumps(case, separators=(",", ":")) + "\n").encode())
    results = summarize(cases)
    summary_path.write_text(
        json.dumps(
            {
                **identity,
                "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )
    print(json.dumps(results["paired"], indent=2))


if __name__ == "__main__":
    main()
