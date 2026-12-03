"""Play and rescore the independently commissioned waiting-cost extension."""

import argparse
import gzip
import hashlib
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from math import comb
from pathlib import Path
from statistics import mean

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parents[1] / "arena"
LOCK_SHA = "32c8111a40691a1edc97b61aa6b7705cb3c42f41a941f0870540a36368dfe9b9"
SCREEN_SHA = "d968bdf5c3e75703d85623b5226cdfa9cd18ed5457aec98251b6642166a6d36e"
STAGE = "confirmation"


def load_module(filename, name):
    spec = importlib.util.spec_from_file_location(name, ORIGINAL / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


original = load_module("run.py", "original_waiting_arena")
prices = load_module("prices.py", "original_waiting_prices")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_inputs():
    prior_lock = (ORIGINAL / "freeze.json").read_bytes()
    assert digest(prior_lock) == LOCK_SHA
    lock = json.loads(prior_lock)
    assert original.sources() == lock["sources"]
    prior = gzip.decompress((ORIGINAL / "screen-games.jsonl.gz").read_bytes())
    assert digest(prior) == SCREEN_SHA
    screen = list(map(json.loads, prior.splitlines()))
    original.verify(screen, lock["stages"]["screen"])
    receipts = json.loads((ORIGINAL / "screen-summary.json").read_bytes())
    assert receipts["freeze_sha256"] == LOCK_SHA and receipts["journal_sha256"] == SCREEN_SHA
    assert receipts["passed"] is False
    assert original.summarize(screen, "screen")["panels"] == receipts["panels"]
    slots = lock["stages"][STAGE]
    assert [r["board"] for r in slots] == list(range(997784000, 997784384))
    assert len({r["layout"] for r in slots + screen}) == 512
    frozen = {
        "extension_protocol_sha256": digest((HERE / "PROTOCOL.md").read_bytes()),
        "extension_runner_sha256": digest(Path(__file__).read_bytes()),
        "descriptive_price_summary_source_sha256": digest((ORIGINAL / "prices.py").read_bytes()),
        "original_source_and_assignments_sha256": LOCK_SHA,
        "previous_screen_raw_sha256": SCREEN_SHA,
        "reserved_assignments_sha256": digest(original.arena.encode(slots)),
        "boards": len(slots),
        "games": 3 * len(slots),
    }
    return slots, screen, frozen


def play_slot(slot):
    # The parent runner was loaded from its frozen file. A top-level wrapper gives
    # spawned workers a regular, importable entry point.
    return original.collect(slot)


def exact_paired(prob):
    gains, losses = len(prob["gained"]), len(prob["lost"])
    flips = gains + losses
    return min(1.0, 2 * sum(comb(flips, k) for k in range(min(gains, losses) + 1)) / 2**flips)


def finishes(rows):
    result = {}
    for arm in original.ARMS:
        scores, places = [], []
        for row in rows:
            seat, scores_at_end = row["seat"], row[arm]["points"]
            focal = scores_at_end[seat]
            scores.append(min(10, focal))
            places.append(
                1 + sum(p > focal for p in scores_at_end) + (scores_at_end.count(focal) - 1) / 2
            )
        result[arm] = {"mean_capped_vp": mean(scores), "mean_tied_place": mean(places)}
    return result


def summarize(rows, screen, raw):
    original_summary = original.summarize(rows, STAGE)
    panels = original_summary["panels"]
    for field, data in panels.items():
        for delta in data["paired"].values():
            delta["exact_paired_p_two_sided"] = exact_paired(delta)
        selected = [r for r in rows if field in ("all", r["field"])]
        data["finishes"] = finishes(selected)
    combined = original.summarize([*screen, *rows], STAGE)["panels"]
    return {
        "journal_sha256": digest(raw),
        "extension_lock_sha256": digest((HERE / "freeze.json").read_bytes()),
        "criteria": original_summary["gates"],
        "meets_all_criteria": original_summary["passed"],
        "panels": panels,
        "decisions": prices.summarize(rows),
        "first_examples": original_summary["examples"],
        "strata": {
            f"{field}/seat{seat}": original.outcomes(
                [r for r in rows if r["field"] == field and r["seat"] == seat]
            )
            for field in original.arena.FIELDS
            for seat in range(4)
        },
        "descriptive_pooled_with_prior_screen": combined,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "play", "score", "replay"))
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    slots, screen, identity = checked_inputs()
    freeze = HERE / "freeze.json"
    if args.mode == "freeze":
        with freeze.open("x") as stream:
            stream.write(json.dumps(identity, indent=2) + "\n")
        print("Locked", digest(freeze.read_bytes()), flush=True)
        return
    assert json.loads(freeze.read_bytes()) == identity
    journal, report = HERE / "games.jsonl.gz", HERE / "summary.json"
    if args.mode == "play":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(play_slot, slots):
                rows.append(row)
                if len(rows) % 32 == 0:
                    print("Resolved", len(rows), "of", len(slots), flush=True)
        original.verify(rows, slots)
        raw = b"".join(original.arena.encode(r) + b"\n" for r in rows)
        journal.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(journal.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
        original.verify(rows, slots)
    result = summarize(rows, screen, raw)
    if args.mode == "play":
        original.arena.dump(report, result)
    else:
        assert json.loads(report.read_bytes()) == result
    if args.mode == "replay":
        _configure_worker()
        boards = {slots[0]["board"], slots[1]["board"], *result["first_examples"].values()}
        for slot, row in zip(slots, rows, strict=True):
            if slot["board"] in boards:
                assert original.arena.encode(play_slot(slot)) == original.arena.encode(row)
        print("Replayed all arms at", sorted(boards))
    print(json.dumps({"wins": result["panels"]["all"]["wins"], "criteria": result["criteria"]}))


if __name__ == "__main__":
    main()
