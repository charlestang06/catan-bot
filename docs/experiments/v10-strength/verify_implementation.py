"""Compare all non-timing fields of paired production records for two implementations."""

import argparse
import json
from pathlib import Path

from analyze import FIELDS, panel
from colonist_rl.v9_research import digest, read


def verify(original, candidate, cache, arm):
    comparisons = {}
    for field in FIELDS:
        before = panel(original / field, cache)
        after = panel(candidate / field, cache)
        old = read(original / field / "manifest.json")
        new = read(candidate / field / "manifest.json")
        for key in ("opponent_lineup", "max_game_steps"):
            if old["spec"][key] != new["spec"][key]:
                raise ValueError(f"{field}: {key} changed")
        report = {}
        for prior, current in (("reference", "reference"), (arm, "candidate")):
            original_rows = before[prior]
            rows = after[current]
            projected = []
            for key, row in sorted(rows.items()):
                first, second = original_rows[key], row
                left = {k: v for k, v in first.items() if "latency_ms" not in k}
                right = {k: v for k, v in second.items() if "latency_ms" not in k}
                if left != right:
                    error = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
                    raise ValueError(f"{field}/{current}/{key} mismatching fields {error}")
                projected.append(right)
            report[current] = {"matched_games": len(projected), "non_timing_receipts_sha256": digest(projected)}
        comparisons[field] = report
    return comparisons


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--arm", default="adaptive")
    args = parser.parse_args()
    print(json.dumps(verify(args.original, args.candidate, args.cache, args.arm), indent=2))
