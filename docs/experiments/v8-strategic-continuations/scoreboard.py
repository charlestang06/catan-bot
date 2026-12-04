"""Recompute every primary screening win result from the physical-board journals."""

import argparse
import gzip
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARMS = {
    "endgame": ("robber", "trade"),
    "midgame": ("single", "follow"),
    "discard": ("hand", "follow"),
}


def pair(row, lane, arm):
    if lane == "midgame":
        return row["stock"], row[arm]
    if lane == "discard":
        return row["arms"]["stock"], row["arms"][arm]
    return row["stock"], row["arms"][arm]


def score(rows, lane, arm):
    rng = np.random.default_rng(811200)
    summary = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in (r["field"], "all")]
        strata = {}
        stock_wins = wins = changed = gained = lost = 0
        for r in group:
            stock, alt = pair(r, lane, arm)
            for result in (stock, alt):
                assert len(result["points"]) == 4 and result["points"][result["winner"]] >= 10
            if stock["trace"] == alt["trace"]:
                assert (stock["winner"], stock["turn"], stock["points"]) == (
                    alt["winner"],
                    alt["turn"],
                    alt["points"],
                )
            changed += stock["trace"] != alt["trace"]
            base = int(stock["winner"] == r["seat"])
            new = int(alt["winner"] == r["seat"])
            stock_wins += base
            wins += new
            gained += new > base
            lost += new < base
            strata.setdefault((r["field"], r["seat"]), []).append(new - base)
        n = len(group)
        estimates = sum(rng.choice(d, (20000, len(d))).sum(axis=1) for d in strata.values()) / n
        m = gained + lost
        p_value = sum(math.comb(m, k) for k in range(gained, m + 1)) / 2**m
        summary[field] = {
            "boards": n,
            "stock": stock_wins,
            "candidate": wins,
            "changed_traces": changed,
            "gained": gained,
            "lost": lost,
            "difference_pp": 100 * (wins - stock_wins) / n,
            "paired_ci95_pp": (100 * np.quantile(estimates, [0.025, 0.975])).tolist(),
            "one_sided_sign_p": p_value,
            "no_flips_upper95_pct": 100 * (1 - 0.05 ** (1 / n)) if m == 0 else None,
        }
    return summary


def scoreboard():
    entries = {}
    for lane, arms in ARMS.items():
        folder = HERE / lane
        manifest = json.loads((folder / "freeze.json").read_bytes())
        stages = manifest.get("stages", manifest.get("schedules"))
        rows = [
            json.loads(s)
            for s in gzip.decompress((folder / "screen-games.jsonl.gz").read_bytes()).splitlines()
        ]
        assert [(r["layout"], r["seat"], r["field"], r["chance"]) for r in rows] == [
            (r["layout"], r["seat"], r["field"], r["chance"]) for r in stages["screen"]
        ]
        for arm in arms:
            entries[lane + "/" + arm] = score(rows, lane, arm)
    # Descriptive multiplicity check across all six primary screened alternatives.
    ordered = sorted(entries, key=lambda name: entries[name]["all"]["one_sided_sign_p"])
    adjusted = 0
    for i, name in enumerate(ordered):
        p = entries[name]["all"]["one_sided_sign_p"]
        adjusted = max(adjusted, min(1, p * (len(entries) - i)))
        entries[name]["all"]["holm_p_six_screens"] = adjusted
    return entries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "check"])
    args = parser.parse_args()
    result = scoreboard()
    path = HERE / "screen-scoreboard.json"
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(
        {
            k: [v["all"]["stock"], v["all"]["candidate"], v["all"]["changed_traces"]]
            for k, v in result.items()
        }
    )
