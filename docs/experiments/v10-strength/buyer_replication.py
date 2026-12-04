"""Pool the independent development replications of the same adaptive proposer."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from analyze import FIELDS, panel, sign_flip

from colonist_rl.v9_research import read

# The initial adaptive screen selected the strategy. These are its subsequent
# development panels, including the bit-equivalent fast implementation.
PANELS = {
    "validate-market": ("adaptive", "v10-adaptive-market"),
    "screen5": ("fast", "v10-fast-market"),
    "validate-both-sides": ("fast", "v10-fast-market"),
    "rebid": ("fast", "v10-fast-market"),
}


def summarize(records, cache):
    seen = set()
    field_counts = {f: Counter() for f in FIELDS}
    stages = {}
    rng = np.random.default_rng(552017)
    bootstrap = np.zeros(40_000)
    all_differences = []
    for stage, (arm, selector) in PANELS.items():
        stage_counts = Counter()
        for field in FIELDS:
            path = records / stage / field
            spec = read(path / "manifest.json")["spec"]
            if (
                spec["role"] != "development"
                or spec["arms"][arm] != selector
                or seen.intersection(spec["boards"])
            ):
                raise ValueError(
                    f"Unexpected selector, role or overlapping development boards in {path}"
                )
            seen.update(spec["boards"])
            rows = panel(path, cache)
            reference, candidate = rows[spec["reference"]], rows[arm]
            if reference.keys() != candidate.keys():
                raise ValueError("Unpaired assignments")
            differences = Counter()
            counts = Counter()
            for key, first in reference.items():
                second = candidate[key]
                if any(
                    type(r["won"]) is not bool or not r["terminated"] or r["truncated"]
                    for r in (first, second)
                ):
                    raise ValueError("Unresolved board in replication summary")
                delta = int(second["won"]) - int(first["won"])
                counts.update(
                    {
                        "games": 1,
                        "reference": int(first["won"]),
                        "candidate": int(second["won"]),
                        "gained": int(delta > 0),
                        "lost": int(delta < 0),
                    }
                )
                differences[key[0]] += delta
            values = list(differences.values())
            bootstrap += rng.choice(values, size=(len(bootstrap), len(values))).sum(axis=1)
            all_differences.extend(values)
            stage_counts.update(counts)
            field_counts[field].update(counts)
        stages[stage] = dict(stage_counts)
    n = 4 * len(all_differences)
    return {
        "role": "development",
        "method": "The initial discovery screen is excluded. Each subsequent, disjoint board is weighted equally. The percentile bootstrap resamples four-seat boards within each stage and opponent field. The sign-flip test reverses all four seats on a board together.",
        "fields": {field: dict(counts) for field, counts in field_counts.items()},
        "stages": stages,
        "all": dict(sum(field_counts.values(), Counter())),
        "difference_pp": 100 * sum(all_differences) / n,
        "board_bootstrap_95_pp": np.quantile(100 * bootstrap / n, [0.025, 0.975]).tolist(),
        "board_sign_flip_p": sign_flip(all_differences),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, help="Parent of the four complete replication stages")
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.records, args.cache), indent=2, allow_nan=False))
