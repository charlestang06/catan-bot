"""Evaluate a frozen confirmation rule from the original checksummed production games."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from analyze import FIELDS, analyze
from package_stage import HERE, collect


def qualify(stage, records, cache):
    freeze = json.loads((HERE / f"{stage}-freeze.json").read_text())
    _, manifests, _ = collect(stage, records, cache)
    for field in FIELDS:
        manifest = manifests[field]
        spec = manifest["spec"]
        path = HERE / "inputs" / stage / f"{field}.json"
        if (
            hashlib.sha256(path.read_bytes()).hexdigest() != freeze["manifests"][path.name]
            or manifest["identity"] != freeze["runtime"]
            or spec["role"] != "confirmation"
            or spec["arms"] != {"reference": "v9-discard-value", "candidate": freeze["candidate"]}
            or len(spec["boards"]) != freeze["boards_per_field"]
        ):
            raise ValueError(
                f"Confirmation assignment or runtime differs from the freeze in {field}"
            )

    summary = analyze(records, cache)
    baseline = summary["reference"]["overall"]
    candidate = summary["candidate"]["overall"]
    paired = summary["candidate"]["paired"]
    rules = freeze["criteria"]
    ratios = {}
    for label, key in (("decision", "median_p95_ms"), ("quote", "median_quote_p95_ms")):
        if not (
            math.isfinite(baseline[key]) and baseline[key] > 0 and math.isfinite(candidate[key])
        ):
            raise ValueError(f"Missing or invalid {label} latency")
        ratios[label] = candidate[key] / baseline[key]
    complete = paired["unresolved"] == 0
    checks = {
        "complete": complete
        and baseline["unresolved"] + candidate["unresolved"] <= rules["max_unresolved"],
        "effect_size": complete
        and paired["difference_pp"] >= rules["minimum_absolute_win_gain_pp"],
        "interval": complete
        and paired["board_bootstrap_95_pp"][0]
        > rules["stratified_board_bootstrap_95_lower_strictly_above"],
        "sign_flip": complete and paired["board_sign_flip_p"] <= rules["board_sign_flip_p_at_most"],
        "decision_time": ratios["decision"] <= rules["max_median_game_p95_ratio_per_latency_kind"],
        "quote_time": ratios["quote"] <= rules["max_median_game_p95_ratio_per_latency_kind"],
    }
    return {
        "qualified": all(checks.values()),
        "checks": checks,
        "source": freeze["runtime"]["source"],
        "assignments_per_arm": candidate["n"],
        "reference_wins": baseline["wins"],
        "candidate_wins": candidate["wins"],
        "paired": paired,
        "latency_ratios": ratios,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("records", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    result = qualify(args.stage, args.records, args.cache)
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(0 if result["qualified"] else 1)
