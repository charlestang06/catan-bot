"""Evaluate a frozen confirmation rule from the original checksummed production games."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from random import Random

from analyze import FIELDS, analyze
from freeze import analysis_hashes
from package_stage import HERE, collect
from reference_audit import git


def committed_freeze(stage, revision=None):
    """Read the original committed predeclaration and compare its exact input bytes."""
    if len(Path(stage).parts) != 1 or stage in {".", ".."}:
        raise ValueError("Invalid confirmation stage")
    repo = HERE.parents[2]
    target = HERE / f"{stage}-freeze.json"
    path = target.relative_to(repo).as_posix()
    if revision is None:
        history = git(repo, "log", "--diff-filter=A", "--format=%H", "--", path).splitlines()
        if len(history) != 1:
            raise ValueError("An unambiguous committed predeclaration is required")
        revision = history[0].decode()
    commit = git(repo, "rev-parse", "--verify", revision + "^{commit}").decode().strip()
    if git(repo, "show", f"{commit}:{path}") != target.read_bytes():
        raise ValueError("Confirmation rule differs from its committed predeclaration")
    for field in FIELDS:
        local = HERE / "inputs" / stage / f"{field}.json"
        if (
            git(repo, "show", f"{commit}:{local.relative_to(repo).as_posix()}")
            != local.read_bytes()
        ):
            raise ValueError(f"{field}: input differs from the predeclaration")
    return json.loads(target.read_bytes()), commit


def qualify(stage, records, cache, *, freeze_commit=None):
    freeze, commit = committed_freeze(stage, freeze_commit)
    if freeze["analysis_sha256"] != analysis_hashes():
        raise ValueError("Qualification analysis differs from the frozen source")
    _, manifests, _ = collect(stage, records, cache)
    assigned = [board for field in FIELDS for board in manifests[field]["spec"]["boards"]]
    generated = Random(freeze["board_generator_seed"]).sample(
        range(2_050_000_000, 2_140_000_000), len(assigned)
    )
    if assigned != generated or set(assigned).intersection(freeze["prior_assigned_boards"]):
        raise ValueError("Confirmation boards differ from the generated independent assignment")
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
            math.isfinite(baseline[key])
            and baseline[key] > 0
            and math.isfinite(candidate[key])
            and candidate[key] > 0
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
        "freeze_commit": commit,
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
    parser.add_argument(
        "--freeze-commit",
        help="Use the announced predeclaration commit; defaults to the commit that first added this stage",
    )
    args = parser.parse_args()
    result = qualify(args.stage, args.records, args.cache, freeze_commit=args.freeze_commit)
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(0 if result["qualified"] else 1)
