"""Sensitivity of the paired win differences to the futures on these exact boards."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPLICATES = 20000
SEED = 997786904


def calculate():
    summary = json.loads((HERE / "summary.json").read_bytes())
    raw = gzip.decompress((HERE / "pairs.jsonl.gz").read_bytes())
    pair_sha = hashlib.sha256(raw).hexdigest()
    assert pair_sha == summary["pairs_sha256"]
    roots = {row["board"]: row for row in summary["positions"]}
    groups = {"override": [], "peers": [], "mixed": []}
    rng = np.random.default_rng(SEED)
    for record in map(json.loads, raw.splitlines()):
        root = roots[record["board"]]
        values = [
            int(p["card"]["winner"] == root["seat"])
            - int(p["settlement"]["winner"] == root["seat"])
            for p in record["futures"]
        ]
        assert len(values) == root["pairs"] and np.mean(values) == root["card_effect"]
        # Both branches of a future stay together. Each board keeps its original sample size.
        draws = rng.choice(values, (REPLICATES, len(values))).mean(axis=1)
        groups["override" if root["price"]["buy_card"] else root["field"]].append(
            (np.mean(values), draws)
        )
    assert all(groups.values()) and sum(map(len, groups.values())) == len(roots)
    estimates = {}
    for name, rows in {**groups, "controls": groups["peers"] + groups["mixed"]}.items():
        estimates[name] = tuple(np.mean(part, axis=0) for part in zip(*rows, strict=True))
    screen = gzip.decompress((HERE / "screen.jsonl.gz").read_bytes())
    assert hashlib.sha256(screen).hexdigest() == summary["screen_sha256"]
    sizes = Counter(
        r["field"]
        for r in map(json.loads, screen.splitlines())
        if "price" in r and not r["price"]["buy_card"]
    )
    weighted = tuple(
        sum(estimates[field][index] * n / sizes.total() for field, n in sizes.items())
        for index in (0, 1)
    )
    estimates["weighted_controls"] = weighted
    estimates["override_minus_weighted_controls"] = tuple(
        a - b for a, b in zip(estimates["override"], weighted, strict=True)
    )
    return {
        "replicates": REPLICATES,
        "seed": SEED,
        "paired_journal_sha256": pair_sha,
        "screen_journal_sha256": summary["screen_sha256"],
        "field_control_population": dict(sizes),
        "estimates": {
            k: {
                "delta_pp": float(100 * mu),
                "fixed_position_ci95_pp": np.quantile(100 * draws, [0.025, 0.975]).tolist(),
            }
            for k, (mu, draws) in estimates.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("write", "verify"))
    args = parser.parse_args()
    result = calculate()
    path = HERE / "fixed-futures.json"
    if args.phase == "write":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(json.dumps(result["estimates"]))
