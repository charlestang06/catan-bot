"""Verify shared-runner artifacts and export per-seat benchmark evidence."""

import argparse
import json
from pathlib import Path
from random import Random

from colonist_rl.v9_research import digest, read, summarize

GAME_FIELDS = (
    "seat", "winner", "won", "terminated", "truncated", "steps", "decision_latency_ms_p95",
)
WORKER_FIELDS = ("fallbacks", "lost", "rebuilds", "resyncs", "iterations")


def paired_intervals(spec, blocks, comparisons):
    """Resample entire board blocks to preserve seat pairing and dependence."""
    reference = spec["reference"]
    boards = spec["boards"]
    intervals = {}
    for arm, comparison in comparisons.items():
        intervals[arm] = None
        if len(boards) < 2 or not comparison["resolved"]:
            continue
        gaps = [
            (sum(row["won"] for row in blocks[arm, board]["rows"])
             - sum(row["won"] for row in blocks[reference, board]["rows"])) / 4
            for board in boards
        ]
        rng = Random(917406)
        samples = sorted(sum(rng.choices(gaps, k=len(gaps))) / len(gaps) for _ in range(30_000))
        intervals[arm] = [samples[749], samples[29249]]
    return intervals


def arm_totals(spec, games):
    totals = {}
    for arm in spec["arms"]:
        rows = [row for board in spec["boards"] for row in games[f"{arm}/{board}"]]
        resolved = [
            row for row in rows if row["terminated"] and not row["truncated"]
            and type(row["won"]) is bool
        ]
        latency = [row["decision_latency_ms_p95"] for row in rows]
        workers = [row["worker"] for row in rows if "worker" in row]
        totals[arm] = {
            "games": len(rows),
            "wins": sum(row["won"] for row in resolved),
            "unresolved": len(rows) - len(resolved),
            "per_game_decision_p95_ms_range": [min(latency), max(latency)],
            "worker_receipts": len(workers),
            **{
                field: sum(worker[field] for worker in workers) if workers else None
                for field in ("fallbacks", "lost", "rebuilds", "resyncs")
            },
        }
    return totals


def report(run, cache):
    manifest = read(run / "manifest.json")
    results = read(run / "results.json")
    spec = manifest["spec"]
    blocks = {}
    games = {}
    expected = {f"{arm}/{board}" for arm in spec["arms"] for board in spec["boards"]}
    if set(results["artifacts"]) != expected:
        raise ValueError("results do not cover all frozen assignments")
    for assignment, key in results["artifacts"].items():
        arm, board_text = assignment.split("/")
        board = int(board_text)
        block = read(cache / f"{key}.json")
        binding = block["binding"]
        if (
            digest(binding) != key
            or binding["identity"] != manifest["identity"]
            or binding["board"] != board
            or binding["policy"] != spec["arms"][arm]
            or binding["opponents"] != spec["opponent_lineup"]
            or binding["max_game_steps"] != spec["max_game_steps"]
            or any(binding.get(field) != spec.get(field) for field in (
                "market_rules", "clockwise_trade_replies", "public_counter_terms",
                "public_bank_and_discards", "leader_trade_audit", "forecast",
            ))
        ):
            raise ValueError(f"cache does not match frozen assignment {assignment}")
        rows = block["rows"]
        if (len(rows) != 4 or {row["seat"] for row in rows} != set(range(4))
                or any(row["board_seed"] != board for row in rows)):
            raise ValueError(f"incomplete seat block {assignment}")
        blocks[arm, board] = block
        games[assignment] = []
        for row in rows:
            game = {field: row[field] for field in GAME_FIELDS}
            worker = row.get("lanzenbrecher", {}).get(str(row["seat"]))
            if worker is not None:
                game["worker"] = {field: worker[field] for field in WORKER_FIELDS}
            games[assignment].append(game)
    if summarize(spec, blocks)["comparisons"] != results["comparisons"]:
        raise ValueError("paired comparison differs from verified games")
    identity = manifest["identity"]
    return results | {
        "manifest_sha256": digest(manifest),
        "runtime_identity_sha256": digest(identity),
        "policy_pins": {
            name: identity[name]
            for name in ("compact256-native", "tsvrn9-v89w", "catanrl-v2-4p")
            if name in identity
        },
        "games": games,
        "arm_totals": arm_totals(spec, games),
        "paired_win_rate_95_percent_whole_board_interval": paired_intervals(
            spec, blocks, results["comparisons"]
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--cache", type=Path, default=Path("runs/research-cache"))
    args = parser.parse_args()
    print(json.dumps(report(args.run, args.cache), indent=2))
