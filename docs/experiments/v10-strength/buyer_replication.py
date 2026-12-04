"""Pool the independent development replications of the same adaptive proposer."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from analyze import FIELDS, panel, sign_flip
from package_stage import HERE, collect
from reference_audit import package_source, pinned_reference

# The initial adaptive screen selected the strategy. These are its subsequent
# development panels, including the bit-equivalent fast implementation.
PANELS = {
    "validate-market": (
        "adaptive",
        "v10-adaptive-market",
        "bf6d318e583dcf2b4ff9bf3c09faa970c3a206c8",
    ),
    "screen5": ("fast", "v10-fast-market", "87acc2c7e027a34dceab3741f8eec4b8aeb05447"),
    "validate-both-sides": ("fast", "v10-fast-market", "cf73ab33e3324e66717d301ee7da91f54cb548a8"),
    "rebid": ("fast", "v10-fast-market", "90c31cee0f94f0b3550fa16fd5443238ac3f938f"),
}


def summarize(records, cache):
    # The discovery panel selected the strategy and cannot supply a replication assignment.
    seen = {
        board
        for field in FIELDS
        for board in json.loads((HERE / "inputs" / "screen3" / f"{field}.json").read_bytes())[
            "boards"
        ]
    }
    field_counts = {f: Counter() for f in FIELDS}
    stages = {}
    rng = np.random.default_rng(552017)
    bootstrap = np.zeros(40_000)
    all_differences = []
    repo = HERE.parents[2]
    tag = pinned_reference(repo)
    for stage, (arm, selector, revision) in PANELS.items():
        # collect checks exact checked-in manifest, all board bindings, four seats and results.
        _, manifests, _ = collect(stage, records / stage, cache)
        expected = {**tag["runtime"], "source": package_source(repo, revision)}
        stage_counts = Counter()
        for field in FIELDS:
            path = records / stage / field
            manifest = manifests[field]
            spec = manifest["spec"]
            if (
                manifest["identity"] != expected
                or spec["role"] != "development"
                or spec["opponent_lineup"] != tag["opponent_lineups"][field]
                or spec["max_game_steps"] != tag["max_game_steps"]
                or spec["arms"][spec["reference"]] != tag["selector"]
                or spec["arms"][arm] != selector
                or seen.intersection(spec["boards"])
            ):
                raise ValueError(
                    f"Unexpected source, benchmark or overlapping development boards in {path}"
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
