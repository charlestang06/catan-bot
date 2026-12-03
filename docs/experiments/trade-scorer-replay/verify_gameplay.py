"""Audit the three frozen gameplay panels and independently rerun eight matched assignments."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from colonist_rl.trades import validate_trade_offer

import freeze_boards
from continuations import layout_hash
from gameplay import run_case

HERE = Path(__file__).resolve().parent
PANELS = ("smoke", "screen", "confirmation")
ARMS = ("baseline", "road", "learned")
BOOTSTRAP_SEED = 198955099
DRAWS = 20_000
PAID = {"BUILD_CITY", "BUILD_ROAD", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"}


def digest(value):
    return hashlib.sha256(value).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def require(condition, error):
    if not condition:
        raise ValueError(error)


def read(path):
    return json.loads(path.read_bytes())


def source_identity():
    lock = read(HERE / "model-lock.json")
    hashes = {name: digest((HERE / name).read_bytes()) for name in lock["inference_files"]}
    require(hashes == lock["inference_files"], "model source hash differs from lock")
    hashes["runner"] = digest((HERE / "gameplay.py").read_bytes())
    hashes["boards"] = digest((HERE / "boards.json").read_bytes())
    return hashes


def audit_case(row, spec, assignment, source):
    seat = assignment["seat"]
    key = (row["board"], row["seat"])
    expected = (source, spec["layout"], assignment["chance"], assignment["clockwise"])
    require((row["source"], row["layout"], row["chance"], row["lineup"]) == expected, (key, "assignment or source"))
    require(set(row["arms"]) == set(ARMS), (key, "arms"))
    setup = row["setup"]
    require(len(setup) == 16, (key, "opening length"))
    require(Counter((s, k) for s, k, t in setup) == {
        (s, k): 2 for s in range(4) for k in ("BUILD_ROAD", "BUILD_SETTLEMENT")
    }, (key, "opening counts"))
    changed = {}
    for name, result in row["arms"].items():
        require(result["winner"] in range(4) and result["won"] is (result["winner"] == seat), (key, name, "winner"))
        require(len(bytes.fromhex(result["trace"])) == 32 and result["turns"] > 0, (key, name, "action trace"))
        times = result["latencies"]
        offers = result["offers"]
        require(len(offers) <= len(times) and all(math.isfinite(t) and t >= 0 for t in times), (key, name, "latency"))
        turns = [o["turn"] for o in offers]
        require(turns == sorted(set(turns)) and all(0 <= t <= result["turns"] for t in turns), (key, name, "offer turn"))
        extra = next((o for o in offers if o["extra"]), None)
        if extra is None:
            require(result["trace"] == row["arms"]["baseline"]["trace"], (key, name, "unexpected divergence"))
            continue
        require(name != "baseline", (key, "baseline extra"))
        capture = row["first_changes"][name]
        require(capture["offer"] == extra, (key, name, "first changed offer"))
        view = view_from_dict(capture["decision"])
        offer = TradeOffer("verify", seat, extra["recipient"], tuple(extra["give"]), tuple(extra["receive"]))
        require(layout_hash(view.board) == spec["layout"] and view.player_id == seat, (key, name, "actor or layout"))
        require(view.context.turn_number == extra["turn"] and validate_trade_offer(offer, view, view.context),
                (key, name, "invalid changed proposal"))
        require(sorted(PAID & {a.kind for a in view.legal_actions}) == extra["paid_before"], (key, name, "legal menu"))
        changed[name] = capture
    require(changed == row["first_changes"], (key, "unexpected first-change capture"))


def independent_summary(rows):
    board_ids = sorted({r["board"] for r in rows})
    cases = {(r["board"], r["seat"]): r for r in rows}
    draws = np.random.default_rng(BOOTSTRAP_SEED).integers(len(board_ids), size=(DRAWS, len(board_ids)))
    result = {}
    pair_name = {(True, True): "both", (True, False): "candidate_only",
                 (False, True): "baseline_only", (False, False): "neither"}
    for arm in ARMS:
        outcomes = [(r["arms"][arm]["won"], r["arms"]["baseline"]["won"]) for r in rows]
        # Use win counts at the whole-board level. Resampling carries every seat together.
        win_difference = [
            sum(int(cases[b, s]["arms"][arm]["won"]) - int(cases[b, s]["arms"]["baseline"]["won"]) for s in range(4))
            for b in board_ids
        ]
        sample = np.array(win_difference)[draws].sum(axis=1) / len(rows)
        offers = [o for r in rows for o in r["arms"][arm]["offers"]]
        timings = [t for r in rows for t in r["arms"][arm]["latencies"]]
        extra = [o for o in offers if o["extra"]]
        bought = [o for o in extra if o["accepted"]]
        by_pool = {}
        for role in ("heuristic", "planner"):
            group = [r for r in rows if role in r["lineup"]]
            if group:
                by_pool[role] = {"games": len(group), "wins": sum(r["arms"][arm]["won"] for r in group),
                                 "baseline_wins": sum(r["arms"]["baseline"]["won"] for r in group)}
        result[arm] = {
            "games": len(rows), "boards": len(board_ids), "wins": sum(w for w, ref in outcomes),
            "discordance": dict(Counter(pair_name[p] for p in outcomes)),
            "delta": sum(win_difference) / len(rows), "whole_board_ci95": np.percentile(sample, [2.5, 97.5]).tolist(),
            "changed_games": sum(arm in r["first_changes"] for r in rows),
            "offer_windows": len(timings), "offers": len(offers), "accepted": sum(o["accepted"] for o in offers),
            "extra": len(extra), "extra_accepted": len(bought),
            "next_spend_after_accepted_extra": dict(Counter(o["first_spend"] or "none" for o in bought)),
            "spent_on_newly_funded_kind": sum(o["first_spend"] in o["newly_legal"] for o in bought),
            "proposal_ms_median_p95": np.percentile(timings, [50, 95]).tolist(), "by_pool": by_pool,
        }
    return result


def stable_case(result):
    # Keep the count of timed decision opportunities and all unmodified case fields.
    row = json.loads(canonical(result))
    for arm in row["arms"].values():
        arm["latencies"] = len(arm["latencies"])
    return canonical(row)


def verify(workers):
    source = source_identity()
    boards = read(HERE / "boards.json")
    require(boards == freeze_boards.manifest(), "regenerated board, lineup, seat, chance, split or engine differs")
    archive = digest((HERE.parent / "second-tournament-replay" / "policy-source.tar.gz").read_bytes())
    require(archive in read(HERE / "protocol.json")["current_policy"], "frozen source archive hash")
    facts = {}
    recorded = {}
    jobs = []
    for panel in PANELS:
        selected = {int(k): v for k, v in boards["boards"].items() if v["panel"] == panel}
        assignments = {(b, slot["seat"]): slot for b, spec in selected.items() for slot in spec["slots"]}
        folder = HERE / "gameplay" / panel
        with gzip.open(folder / "cases.jsonl.gz", "rt") as stream:
            rows = [json.loads(line) for line in stream]
        keys = [(r["board"], r["seat"]) for r in rows]
        require(keys == sorted(assignments), (panel, "missing, duplicate, unordered or extra games"))
        for key, row in zip(keys, rows, strict=True):
            audit_case(row, selected[key[0]], assignments[key], source)
            if panel == "smoke" or (panel == "confirmation" and key[0] == min(selected)):
                jobs.append((key[0], assignments[key]))
                recorded[key] = row
        results = independent_summary(rows)
        stored = read(folder / "summary.json")
        for arm in ARMS:
            require(results[arm] == stored[arm], (panel, arm, "summary mismatch",
                    [k for k in results[arm].keys() | stored[arm].keys() if results[arm].get(k) != stored[arm].get(k)]))
        require(set(stored) == set(ARMS), (panel, "extra summary arm"))
        facts[panel] = {
            "boards": len(selected), "assignments": len(rows), "arm_games": len(rows) * len(ARMS),
            "verified_cases_sha256": digest((folder / "cases.jsonl.gz").read_bytes()),
            "verified_summary_sha256": digest((folder / "summary.json").read_bytes()),
            "verified_summary_fields_per_arm": len(results["baseline"]), "summaries_equal": True,
            "wins": {a: results[a]["wins"] for a in ARMS},
            "paired_win_difference_ci95": {a: results[a]["whole_board_ci95"] for a in ARMS},
        }
        print(f"{panel}: {len(rows)} stored cases and every summary field verified", flush=True)

    replayed = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for case in pool.map(run_case, jobs):
            key = (case["board"], case["seat"])
            old = stable_case(recorded[key])
            new = stable_case(case)
            require(new == old, (key, "replayed full case differs after canonicalizing latency values"))
            replayed.append({
                "board": key[0], "seat": key[1], "replayed_arms": list(ARMS),
                "canonical_case_sha256": digest(new), "stored_case_sha256_after_same_normalization": digest(old),
                "wins": {name: run["won"] for name, run in case["arms"].items()},
                "changed_observations": sorted(case["first_changes"]),
            })
        print(f"{len(replayed)} assignments replayed across three arms", flush=True)
    return {
        "verified": True, "verified_source": source, "verified_frozen_planner_archive_sha256": archive,
        "verified_engine": boards["baseline"]["engine"], "protocol_sha256": boards["protocol_sha256"],
        "verified_panel_results": facts, "bootstrap_draws": DRAWS, "whole_board_bootstrap_seed": BOOTSTRAP_SEED,
        "rerun_design": "All four seats on the excluded smoke board and the lowest-numbered confirmation board.",
        "comparison": "Canonical JSON of every case field, replacing only per-actor decision latencies with the length of each list. Includes all action digests, setup moves, winners, trade terms and outcomes, and changed predecision observations.",
        "full_game_reruns": len(replayed) * len(ARMS), "replayed_assignments": replayed,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 4), default=3)
    parser.add_argument("--receipt", type=Path, default=HERE / "gameplay-verification.json")
    args = parser.parse_args()
    result = verify(args.workers)
    args.receipt.write_text(json.dumps(result, indent=2) + "\n")
