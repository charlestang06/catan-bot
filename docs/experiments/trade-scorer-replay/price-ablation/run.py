"""Play a paired smoke or board panel using the frozen parent full-game loop."""
import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from time import monotonic

import numpy as np
import gameplay
from colonist_rl.adapters.observation_io import observation_to_dict
from continuations import encode, identity
from freeze import HERE, SOURCES, digest
from learned_trade import LearnedFallbackPolicy
from ranking import ComparisonRanker

ARMS = ("learned", "size_prior")


@lru_cache(maxsize=1)
def frozen():
    path = HERE / "boards.json"
    data = json.loads(path.read_text())
    assert data["sources"] == {s: digest(HERE/s) for s in SOURCES}
    assert data["baseline"] == identity()
    return data


def terms(offer):
    if offer is None:
        return None
    return offer["recipient"], tuple(offer["give"]), tuple(offer["receive"])


def play_arm(board, slot, name):
    masses = {int(size): n for size, n in frozen()["development_size_masses"].items()}
    ranker = ComparisonRanker(name, masses)
    # The parent loop takes its board book and two policy factories from module
    # configuration. Each worker runs one arm at a time in its own process.
    gameplay.BOARDS = frozen()
    gameplay.ARMS = {name: lambda: LearnedFallbackPolicy(ranker)}
    result = gameplay.game(board, slot, name)
    ranker.verify_frozen()
    for offer in result["offers"]:
        offer.pop("observation", None)
    return result, ranker.entries


def run_pair(job):
    board, slot = job
    seat = slot["seat"]
    order = ARMS if (board + seat) % 2 == 0 else ARMS[::-1]
    runs, entries = {}, {}
    for name in order:
        runs[name], entries[name] = play_arm(board, slot, name)
    a, b = (runs[name] for name in ARMS)
    assert len(a["setup"]) == 16 and a["setup"] == b["setup"]
    common_rolls = min(len(a["rolls"]), len(b["rolls"]))
    assert common_rolls and a["rolls"][:common_rolls] == b["rolls"][:common_rolls]
    by_turn = {name: {o["turn"]: o for o in runs[name]["offers"]} for name in ARMS}
    first = None
    checked = 0
    for turn in sorted(set(a["windows"]) | set(b["windows"])):
        assert a["windows"][turn] == b["windows"][turn], "intervening ordinary choice differed"
        checked += 1
        left, right = (by_turn[name].get(turn) for name in ARMS)
        if terms(left) == terms(right):
            continue
        assert left and right and left["extra"] and right["extra"], "dispatch gate differed"
        assert left["trace_before"] == right["trace_before"] == a["windows"][turn]
        ea, eb = (entries[name][turn] for name in ARMS)
        assert ea.view == eb.view and ea.by_size == eb.by_size
        first = {"turn": turn, "trace_before": left["trace_before"], "eligible_by_size": ea.by_size,
                 "offers": {name: by_turn[name][turn] for name in ARMS},
                 "observation": observation_to_dict(ea.view)}
        break
    if first is None:
        assert a["trace"] == b["trace"] and a["winner"] == b["winner"]
    metrics = {}
    for name, result in runs.items():
        metrics[name] = {k: result[k] for k in ("won","winner","turns","trace","latencies","offers")}
        metrics[name]["fallback_audited"] = len(entries[name])
    return {"board": board, "seat": seat, "clockwise": slot["clockwise"], "chance": slot["chance"],
            "layout": frozen()["boards"][str(board)]["layout"], "setup": a["setup"],
            "common_rolls_checked": common_rolls, "common_windows_checked": checked,
            "first_change": first, "arms": metrics}


def summary(rows):
    protocol = json.loads((HERE/"protocol.json").read_text())
    boards = sorted({r["board"] for r in rows})
    assert all({r["seat"] for r in rows if r["board"] == b} == set(range(4)) for b in boards)
    pair_types = Counter()
    block = Counter()
    for row in rows:
        a, b = (row["arms"][name]["won"] for name in ARMS)
        pair_types["both" if a and b else "learned_only" if a else "size_prior_only" if b else "neither"] += 1
        block[row["board"]] += int(a)-int(b)
    deltas = np.asarray([block[board]/4 for board in boards])
    rng = np.random.default_rng(protocol["bootstrap_seed"])
    draws = rng.integers(len(boards), size=(protocol["bootstrap_draws"], len(boards)))
    diff = [r["first_change"] for r in rows if r["first_change"] is not None]
    change_types = Counter()
    for record in diff:
        a, b = (record["offers"][k] for k in ARMS)
        price = (a["give"], a["receive"]) != (b["give"], b["receive"])
        partner = a["recipient"] != b["recipient"]
        change_types["price_and_partner" if price and partner else "price_only" if price else "partner_only"] += 1
    stats = {}
    for name in ARMS:
        arm = [r["arms"][name] for r in rows]
        costs = [x for a in arm for x in a["latencies"]]
        offers = [o for a in arm for o in a["offers"]]
        extra = [o for o in offers if o["extra"]]
        accepted = [o for o in extra if o["accepted"]]
        stats[name] = {"wins": sum(a["won"] for a in arm), "windows": len(costs), "offers": len(offers),
                       "accepted": sum(o["accepted"] for o in offers), "fallback_offers": len(extra),
                       "fallback_accepted": len(accepted), "fallback_price_size": dict(Counter(sum(o["give"]) for o in extra)),
                       "next_spend_after_accepted_fallback": dict(Counter(o["first_spend"] or "none" for o in accepted)),
                       "spent_on_newly_funded_kind": sum(o["first_spend"] in o["newly_legal"] for o in accepted),
                       "fallback_views_audited": sum(a["fallback_audited"] for a in arm),
                       "proposal_ms_median_p95": np.quantile(costs, [.5,.95]).tolist(),
                       "wins_by_opponent": {role: sum(r["arms"][name]["won"] for r in rows if role in r["clockwise"])
                                            for role in ("planner","heuristic")},
                       "wins_by_seat": [sum(r["arms"][name]["won"] for r in rows if r["seat"] == i) for i in range(4)]}
    return {"board_manifest_sha256": digest(HERE/"boards.json"), "assignments": len(rows), "boards": len(boards),
            "discordance": dict(pair_types), "learned_minus_prior": float(np.mean(deltas)),
            "whole_board_ci95": np.quantile(deltas[draws].mean(axis=1), [.025,.975]).tolist() if len(boards)>1 else None,
            "board_net_wins": [block[b] for b in boards], "first_change_games": len(diff),
            "first_change_type": dict(change_types), "common_rolls_checked": sum(r["common_rolls_checked"] for r in rows),
            "common_windows_checked": sum(r["common_windows_checked"] for r in rows), "arms": stats}


def run(panel, workers):
    receipt = frozen()
    jobs = [(int(board), slot) for board, b in receipt["boards"].items() if b["panel"] == panel for slot in b["slots"]]
    start = monotonic()
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(run_pair, job) for job in jobs]
        for finished in as_completed(pending):
            rows.append(finished.result())
            if len(rows) % 16 == 0 or len(rows) == len(jobs):
                print(f"{len(rows)}/{len(jobs)} matched assignments verified in {monotonic()-start:.1f}s", flush=True)
    rows.sort(key=lambda r: (r["board"], r["seat"]))
    out = HERE / panel
    out.mkdir(exist_ok=True)
    gameplay.write_gz(out/"cases.jsonl.gz", rows)
    numbers = summary(rows)
    (out/"summary.json").write_text(json.dumps(numbers, indent=2)+"\n")
    print(f'{panel} wins: learned {numbers["arms"]["learned"]["wins"]}, prior {numbers["arms"]["size_prior"]["wins"]}', flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=["smoke","panel"])
    parser.add_argument("--workers", type=int, choices=range(1,5), default=4)
    args = parser.parse_args()
    run(args.panel, args.workers)
