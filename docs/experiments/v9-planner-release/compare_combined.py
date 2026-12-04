"""Compare the combined V9 challenger with its three controls on fresh boards.

Run with PYTHONHASHSEED=0. Seeds 947030000 through 947030013 are the registered
two boards per field, each played from all four seats by all four policies.
The primary outcome is a focal win. The three paired contrasts subtract each control
from the combined policy, using all four seats together as one board cluster.
"""

import argparse
import gzip
import hashlib
import json
import os
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

from check_challengers import FIELDS, HERE, digest, play_game

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment

SEED = 947030000
ARMS = ("v9-directed", "v9-robber", "v9-neural-value", "v9-robber-neural-value")
COMBINED = ARMS[-1]


def assignments():
    for number, (field, roles) in enumerate(FIELDS.items()):
        for board in range(2):
            seed = SEED + 2 * number + board
            rivals = roles[board:] + roles[:board]
            for seat in range(4):
                yield field, seed, seat, rivals


def first_difference(combined, control, seat):
    for index, (left, right) in enumerate(zip(combined, control)):
        if left != right:
            if left[:2] != right[:2] or left[1] != seat:
                raise ValueError("identical history diverged outside the focal decision")
            return {
                "prior_events": index,
                "prior_events_sha256": digest(combined[:index]),
                "turn": left[0],
                "combined_phase": left[2],
                "control_phase": right[2],
                "combined_choice": left[3],
                "control_choice": right[3],
            }
    if len(combined) != len(control):
        raise ValueError("a full game ended before an identical history")
    return None


def quartet(job):
    field, seed, seat, rivals = job
    tape_seed = _key(seed, 814706, seat)
    rows, histories = {}, {}
    common_rolls = {}
    for arm in ARMS:
        events = []
        row = play_game(seed, seat, arm, rivals, events=events)
        row.update(arm=arm, seed=seed, seat=seat, field=field, rivals=rivals, tape_seed=tape_seed)
        if row["truncated"] or row["winner"] not in range(4):
            raise ValueError(f"unfinished game: {field} {seed} {arm} seat {seat}")
        for turn, roll in row["rolls"]:
            if common_rolls.setdefault(turn, roll) != roll:
                raise ValueError(f"different dice on shared turn {turn}")
        rows[arm], histories[arm] = row, events
    if len({(row["board"], row["deck"]) for row in rows.values()}) != 1:
        raise ValueError("matched arms have different initial boards or decks")
    rows[COMBINED]["first_difference"] = {
        control: first_difference(histories[COMBINED], histories[control], seat)
        for control in ARMS[:-1]
    }
    return list(rows.values())


def wins(rows, arm):
    return sum(r["winner"] == r["seat"] for r in rows if r["arm"] == arm)


def chance_audit(rows):
    records = {(r["seed"], r["seat"], r["arm"]): r for r in rows}
    rolls = steals = 0
    for field, seed, seat, rivals in assignments():
        group = [records[seed, seat, arm] for arm in ARMS]
        if (
            any(
                (r["field"], tuple(r["rivals"]), r["tape_seed"])
                != (field, rivals, _key(seed, 814706, seat))
                for r in group
            )
            or len({(r["board"], r["deck"]) for r in group}) != 1
        ):
            raise ValueError(f"mismatched conditions on seed {seed} seat {seat}")
        shared = set.intersection(*(set(dict(r["rolls"])) for r in group))
        dice = [dict(r["rolls"]) for r in group]
        if any(len({arm[turn] for arm in dice}) != 1 for turn in shared):
            raise ValueError(f"mismatched dice on seed {seed} seat {seat}")
        rolls += len(shared)
        steal_counts = [Counter({int(t): n for t, n in r["steals_by_turn"].items()}) for r in group]
        steals += sum(
            (steal_counts[0] & steal_counts[1] & steal_counts[2] & steal_counts[3]).values()
        )
    return {"quartets": 56, "shared_dice_turns": rolls, "shared_steal_rng_coordinates": steals}


def summary(rows, raw, archive):
    boards = sorted({row["seed"] for row in rows})
    if len(rows) != 224 or len(boards) != 14 or len({r["board"] for r in rows}) != 14:
        raise ValueError("expected four arms and four seats on each of fourteen physical boards")
    contrasts = {}
    for control in ARMS[:-1]:
        swings = []
        gains = losses = 0
        for seed in boards:
            group = [r for r in rows if r["seed"] == seed]
            by_arm = {(r["seat"], r["arm"]): r["winner"] == r["seat"] for r in group}
            changes = [by_arm[seat, COMBINED] - by_arm[seat, control] for seat in range(4)]
            swings.append(100 * statistics.mean(changes))
            gains += changes.count(1)
            losses += changes.count(-1)
        difference = statistics.mean(swings)
        # Two-sided 95% t interval across the 14 independent, four-seat board clusters.
        margin = 2.160368656 * statistics.stdev(swings) / len(swings) ** 0.5
        first_phases = Counter()
        for row in rows:
            if row["arm"] == COMBINED:
                change = row["first_difference"][control]
                first_phases[change["combined_phase"] if change else "identical_game"] += 1
        contrasts[control] = {
            "gain_seats": gains,
            "loss_seats": losses,
            "difference_pp": round(difference, 2),
            "paired_board_t95_pp": [round(difference - margin, 2), round(difference + margin, 2)],
            "first_divergence_phases": dict(first_phases),
        }
    activity = {}
    for arm in ARMS:
        activity[arm] = {}
        for key in ("search_counts", "learned_counts", "trade_counts"):
            count = Counter()
            for row in rows:
                if row["arm"] == arm:
                    count.update(row[key])
            activity[arm][key] = dict(count)
    return {
        "seed_range": [SEED, SEED + 13],
        "physical_boards": len(boards),
        "assignments_per_arm": len(rows) // len(ARMS),
        "terminal_games": len(rows),
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "archive_sha256": hashlib.sha256(archive).hexdigest(),
        "chance_pairing": "Matched board, opponent seeds, deck and turn/index dice and steal randomness within each quartet. Steals can draw different resources from different hands.",
        "verified_chance_overlap": chance_audit(rows),
        "uncertainty": "Unadjusted, two-sided 95% paired t interval over 14 board win-rate differences. Each board contains all four seats; two boards per field.",
        "wins": {arm: wins(rows, arm) for arm in ARMS},
        "per_field_wins_of_8": {
            field: {arm: wins([r for r in rows if r["field"] == field], arm) for arm in ARMS}
            for field in FIELDS
        },
        "assignments_differing_from_both_single_components": sum(
            row["first_difference"]["v9-robber"] is not None
            and row["first_difference"]["v9-neural-value"] is not None
            for row in rows
            if row["arm"] == COMBINED
        ),
        "combined_minus_control": contrasts,
        "focal_activity": activity,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--out-dir", type=Path, default=HERE / "results")
    parser.add_argument(
        "--verify-results", action="store_true", help="recompute the report from the stored games"
    )
    parser.add_argument(
        "--replay-sample", action="store_true", help="also replay the first four-arm assignment"
    )
    args = parser.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "0" or sys.flags.hash_randomization or args.workers < 1:
        parser.error("start Python with PYTHONHASHSEED=0 and choose at least one worker")
    if args.verify_results or args.replay_sample:
        archive = (args.out_dir / "combined-games.jsonl.gz").read_bytes()
        raw = gzip.decompress(archive)
        rows = list(map(json.loads, raw.splitlines()))
        report = summary(rows, raw, archive)
        if report != json.loads((args.out_dir / "combined.json").read_text()):
            raise ValueError("stored report differs from the matched game records")
        print(f"Verified {report['terminal_games']} games and all paired comparisons.")
        if args.replay_sample:
            verify_engine_installation()
            _configure_worker()
            job = next(assignments())
            actual = quartet(job)
            expected = [r for r in rows if (r["seed"], r["seat"]) == job[1:3]]
            if json.loads(json.dumps(actual)) != expected:
                raise ValueError("sampled four-arm replay differs from the stored game records")
            print(
                f"Replayed every recorded field from the four games on seed {job[1]}, seat {job[2]}."
            )
        sys.exit(0)
    verify_engine_installation()
    rows = []
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(
            max_workers=args.workers, initializer=_configure_worker, mp_context=get_context("spawn")
        ) as pool,
    ):
        jobs = [pool.submit(quartet, job) for job in assignments()]
        for done, future in enumerate(as_completed(jobs), 1):
            rows.extend(future.result())
            if done % 7 == 0:
                print(f"{done}/56 matched seat assignments complete", flush=True)
    rows.sort(key=lambda row: (row["seed"], row["seat"], ARMS.index(row["arm"])))
    raw = b"".join(
        (json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n").encode() for r in rows
    )
    archive = gzip.compress(raw, mtime=0)
    report = summary(rows, raw, archive)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "combined-games.jsonl.gz").write_bytes(archive)
    (args.out_dir / "combined.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["wins"]), flush=True)
