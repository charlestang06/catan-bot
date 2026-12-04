"""Bind the single chosen release candidate and previously unused boards before confirmation."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from random import Random

from analyze import FIELDS
from reference_audit import TAG, package_source, pinned_reference

from colonist_rl.dynamic_play import dynamic_v9_identity
from colonist_rl.v9_research import identity, validate

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def analysis_hashes():
    names = ("analyze.py", "freeze.py", "package_stage.py", "qualify.py", "reference_audit.py")
    return {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in names}


def check_reference(repo, runtime, audit):
    tag = pinned_reference(repo)
    assets = {**tag["package_asset_sha256"], "uv.lock": tag["uv_lock_sha256"]}
    if (
        audit["tag"] != TAG
        or audit["reference_commit"] != tag["commit"]
        or audit["reference_source"] != tag["runtime"]["source"]
        or audit["focal_identity"] != tag["policy_identity"]
        or dynamic_v9_identity(tag["selector"]) != tag["policy_identity"]
        or audit["verified_sha256"] != assets
        or {**runtime, "source": tag["runtime"]["source"]} != tag["runtime"]
    ):
        raise ValueError("Reference or execution environment differs from the annotated benchmark")
    actual = runtime["source"]
    if (
        actual != audit["candidate_source"]
        or actual != package_source(repo, "HEAD")
        or actual != package_source(repo, audit["candidate_commit"])
    ):
        raise ValueError("Release package differs from the audited candidate or committed checkout")
    for name, expected in assets.items():
        if hashlib.sha256((repo / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Reference asset or dependency lock differs: {name}")
    return tag


def used_boards(directories):
    boards = set()
    for directory in directories:
        if not directory.is_dir():
            raise ValueError(f"Missing prior input directory {directory}")
        for path in directory.rglob("*.json"):
            packet = json.loads(path.read_bytes())
            if isinstance(packet, dict):
                # A runner manifest wraps its specification in a checksummed payload.
                if "payload" in packet:
                    packet = packet["payload"]
                if isinstance(packet, dict):
                    boards.update(packet.get("spec", packet).get("boards", []))
    return boards


def write_freeze(stage, size, seed, selector, selection, budget, additional_inputs):
    if len(Path(stage).parts) != 1 or stage in {".", ".."} or size < 1 or not 0 < budget <= 0.05:
        raise ValueError("Invalid stage name, board count or significance level")
    output = HERE / "inputs" / stage
    target = HERE / f"{stage}-freeze.json"
    if output.exists() or target.exists():
        raise ValueError("This stage already exists")
    prior = used_boards((HERE / "inputs", HERE.parent / "v10" / "manifests", *additional_inputs))
    # Earlier panels sample from a different integer interval. Still check every ID.
    boards = Random(seed).sample(range(2_050_000_000, 2_140_000_000), size * len(FIELDS))
    if prior.intersection(boards):
        raise ValueError("A board has already been used")
    analysis = analysis_hashes()
    analysis_files = [str((HERE / filename).relative_to(REPO)) for filename in analysis]
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--", "src", "pyproject.toml", "uv.lock", *analysis_files],
        cwd=REPO,
    ).strip():
        raise ValueError("Commit the release runtime and qualification analysis before freezing")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    runtime = identity()
    audit = json.loads((HERE / "reference-audit.json").read_text())
    tag = check_reference(REPO, runtime, audit)
    candidate_identity = dynamic_v9_identity(selector)
    if candidate_identity == tag["policy_identity"]:
        raise ValueError("Candidate and reference resolve to the same policy")
    manifests = {}
    for i, field in enumerate(FIELDS):
        spec = json.loads((HERE / "inputs" / "validate" / f"{field}.json").read_text())
        if (
            spec["opponent_lineup"] != tag["opponent_lineups"][field]
            or spec["max_game_steps"] != tag["max_game_steps"]
            or spec["arms"][spec["reference"]] != tag["selector"]
        ):
            raise ValueError(f"{field}: source template differs from the pinned benchmark")
        spec.update(
            role="confirmation",
            hypothesis=f"Held-out stable V10 qualification in the {field} field",
            arms={"reference": "v9-discard-value", "candidate": selector},
            boards=boards[i * size : (i + 1) * size],
        )
        manifests[f"{field}.json"] = (json.dumps(validate(spec), indent=2) + "\n").encode()
    freeze = {
        "source_commit": source,
        "runtime": runtime,
        "pinned_v9_commit": audit["reference_commit"],
        "verified_sha256": audit["verified_sha256"],
        "candidate": selector,
        "candidate_identity": candidate_identity,
        "reference_identity": tag["policy_identity"],
        "audited_package_commit": audit["candidate_commit"],
        "analysis_sha256": analysis,
        "prior_assigned_boards": sorted(prior),
        "candidate_selection": selection,
        "board_generator_seed": seed,
        "boards_per_field": size,
        "prior_assigned_board_ids_checked": len(prior),
        "overlap_with_prior_boards": 0,
        "criteria": {
            "minimum_absolute_win_gain_pp": 5.0,
            "stratified_board_bootstrap_95_lower_strictly_above": 0.0,
            "board_sign_flip_p_at_most": budget,
            "max_unresolved": 0,
            "max_median_game_p95_ratio_per_latency_kind": 2.0,
            "bootstrap_draws": 40000,
            "bootstrap_rng": 552017,
        },
        "manifests": {k: hashlib.sha256(v).hexdigest() for k, v in manifests.items()},
    }
    output.mkdir()
    for name, data in manifests.items():
        (output / name).write_bytes(data)
    target.write_text(json.dumps(freeze, indent=2) + "\n")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage")
    parser.add_argument("--boards-per-field", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument(
        "--selection", required=True, help="Development-only basis for the sole finalist"
    )
    parser.add_argument("--selector", default="v10")
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--additional-inputs", type=Path, action="append", default=[])
    args = parser.parse_args()
    print(
        write_freeze(
            args.stage,
            args.boards_per_field,
            args.seed,
            args.selector,
            args.selection,
            args.alpha,
            args.additional_inputs,
        )
    )
