"""Fresh full-game H pilot and confirmation for a byte-pinned opening model."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

from colonist_rl.engine_identity import BACKEND_VERSION, verify_engine_installation
from colonist_rl.second_settlement_outcome import load_frozen_model
from tools.run_second_settlement_feasibility import _check_clearance, _ignored_output
from tools.run_second_settlement_feasibility import checkout_identity as base_checkout_identity
from tools.second_settlement_counterfactual import read_verified_json, write_exclusive_json
from tools.second_settlement_h_panel import panel_schedule, run_panel_journals
from tools.validate_second_settlement_model import verify_fit_receipt

ROOT = Path(__file__).resolve().parents[1]
_CLEARANCE_SHA = "627c5f7c89a61614f4b3296d739c94c00fec833bf016b2deb4591fe0e02b295e"
_ARCHIVE_SHA = "39a7cd47b66722ffca44143d6e863f5e1ae942cefcefd150f949cb82ac679058"
_DEADLINE_SECONDS = 3600


def checkout_identity() -> tuple[str, str, dict[str, str]]:
    """Bind this panel source in addition to the frozen raw/H/engine source."""
    commit, tree, files = base_checkout_identity()
    for relative in (
        "tools/second_settlement_h_panel.py",
        "tools/run_second_settlement_h_panel.py",
        "tools/second_settlement_h_readout.py",
        "tools/score_second_settlement_h_panel.py",
        "tools/second_settlement_validation.py",
    ):
        files[relative] = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
    status = subprocess.run(
        ("git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=normal"),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    if status:
        raise ValueError("H panel source checkout changed during identity verification")
    if verify_engine_installation()["backend_version"] != BACKEND_VERSION:
        raise ValueError("H panel backend differs from frozen source")
    return commit, tree, files


def check_prior_gate(
    role: str,
    path: Path,
    *,
    expected_sha256: str,
    model_sha256: str,
    fit_sha256: str,
    label_sha256: str | None = None,
) -> dict:
    """Refuse a panel whose exact prerequisite has not passed."""
    report = read_verified_json(path, expected_sha256)
    if role == "H_PILOT":
        valid = (
            report.get("format") == "second-settlement-label-validation/1"
            and report.get("gate") == "OPEN_H_PILOT"
            and report.get("model_sha256") == model_sha256
            and report.get("fit_readout_sha256") == fit_sha256
            and report.get("board_count") == 16
            and report.get("case_count") == 64
            and report.get("matched_games") == 2560
            and report.get("changed_roots", 0) >= 8
            and report.get("changed_boards", 0) >= 4
            and report.get("learned_minus_raw_net_wins", 0) >= 8
        )
    elif role == "H_CONFIRMATION":
        valid = (
            report.get("format") == "second-settlement-h-pilot/1"
            and report.get("gate") == "OPEN_H_CONFIRMATION"
            and report.get("model_sha256") == model_sha256
            and report.get("fit_readout_sha256") == fit_sha256
            and label_sha256 is not None
            and report.get("prior_gate_sha256") == label_sha256
            and report.get("planned_games") == 192
            and report.get("completed_games") == 192
            and report.get("blind_audit_passed") is True
        )
    else:
        raise ValueError("unknown fresh H panel role")
    if not valid:
        raise ValueError("H panel prior gate or model identity differs from required receipt")
    return report


def _model_and_fit(model_path: Path, model_sha: str, fit_path: Path, fit_sha: str):
    bundle = read_verified_json(model_path, model_sha)
    model = load_frozen_model(model_path, expected_sha256=model_sha)
    verify_fit_receipt(
        fit_path,
        expected_sha256=fit_sha,
        model_sha256=model_sha,
        model_data_sha256=bundle["train_data_sha256"],
        model_regularization=bundle["regularization"],
    )
    return model


def _manifest(
    role: str,
    *,
    commit: str,
    tree: str,
    files: dict[str, str],
    model_sha: str,
    fit_sha: str,
    prior_sha: str,
    label_sha: str,
) -> dict:
    return {
        "format": "second-settlement-h-panel/1",
        "role": role,
        "source_commit": commit,
        "source_tree": tree,
        "source_files_sha256": files,
        "backend": BACKEND_VERSION,
        "backend_seed_offset": 1,
        "model_sha256": model_sha,
        "fit_readout_sha256": fit_sha,
        "prior_gate_sha256": prior_sha,
        "label_validation_readout_sha256": label_sha,
        "clearance_sha256": _CLEARANCE_SHA,
        "archive_manifest_sha256": _ARCHIVE_SHA,
        "schedule": [list(item) for item in panel_schedule(role)],
        "planned_games": len(panel_schedule(role)),
        "arms": ["raw", "learned", "H"],
        "opponent_policy_seed": "logical_board_seed + absolute_seat",
        "focal_H_policy_seed": "logical_board_seed + absolute_seat",
        "domestic_offers": False,
        "max_steps": 20000,
        "wall_cap_seconds": _DEADLINE_SECONDS,
        "worker_count": 1,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run"))
    parser.add_argument("--role", choices=("H_PILOT", "H_CONFIRMATION"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clearance-dir", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--fit-readout", type=Path, required=True)
    parser.add_argument("--fit-readout-sha256", required=True)
    parser.add_argument("--prior-readout", type=Path, required=True)
    parser.add_argument("--prior-sha256", required=True)
    parser.add_argument("--label-readout", type=Path)
    parser.add_argument("--label-sha256")
    parser.add_argument("--manifest-sha256", help="required for run mode")
    args = parser.parse_args(argv)
    output = _ignored_output(args.output)
    if args.mode == "run" and args.manifest_sha256 is None:
        parser.error("run requires the exact frozen manifest SHA-256")
    if args.role == "H_CONFIRMATION" and (args.label_readout is None or args.label_sha256 is None):
        parser.error("H confirmation requires the exact positive label-validation receipt")
    if args.role == "H_PILOT" and (args.label_readout is not None or args.label_sha256 is not None):
        parser.error("H pilot uses --prior-readout as its label-validation receipt")
    started = time.monotonic()
    _check_clearance(args.clearance_dir)
    model = _model_and_fit(args.model, args.model_sha256, args.fit_readout, args.fit_readout_sha256)
    label_sha = args.prior_sha256 if args.role == "H_PILOT" else args.label_sha256
    if args.role == "H_CONFIRMATION":
        check_prior_gate(
            "H_PILOT",
            args.label_readout,
            expected_sha256=label_sha,
            model_sha256=args.model_sha256,
            fit_sha256=args.fit_readout_sha256,
        )
    check_prior_gate(
        args.role,
        args.prior_readout,
        expected_sha256=args.prior_sha256,
        model_sha256=args.model_sha256,
        fit_sha256=args.fit_readout_sha256,
        label_sha256=label_sha if args.role == "H_CONFIRMATION" else None,
    )
    commit, tree, files = checkout_identity()
    expected = _manifest(
        args.role,
        commit=commit,
        tree=tree,
        files=files,
        model_sha=args.model_sha256,
        fit_sha=args.fit_readout_sha256,
        prior_sha=args.prior_sha256,
        label_sha=label_sha,
    )
    if args.mode == "freeze":
        if args.manifest_sha256 is not None:
            parser.error("freeze does not accept a prior manifest SHA-256")
        output.mkdir(parents=True, exist_ok=False)
        sha = write_exclusive_json(output / "MANIFEST.json", expected)
        print(
            json.dumps(
                {
                    "mode": "freeze",
                    "role": args.role,
                    "manifest_sha256": sha,
                    "planned_games": expected["planned_games"],
                },
                sort_keys=True,
            )
        )
        return 0
    actual = read_verified_json(output / "MANIFEST.json", args.manifest_sha256)
    if actual != expected:
        raise ValueError("H panel manifest differs from clean source, model, prior gate or role")
    if checkout_identity() != (commit, tree, files):
        raise ValueError("H panel source changed before first outcome")
    remaining = _DEADLINE_SECONDS - (time.monotonic() - started)
    if remaining <= 0:
        raise TimeoutError("H panel deadline expired before first outcome")
    result = run_panel_journals(
        output / "run",
        role=args.role,
        schedule=panel_schedule(args.role),
        model=model,
        manifest_sha256=args.manifest_sha256,
        deadline_seconds=remaining,
        model_sha256=args.model_sha256,
        prior_gate_sha256=args.prior_sha256,
    )
    print(
        json.dumps(
            {
                "mode": "run",
                "role": args.role,
                "completed_games": result["completed_games"],
                "elapsed_seconds": result["elapsed_seconds"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
