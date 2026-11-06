"""Select and serialize the public second-settlement model on TRAIN_FIT only."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from colonist_rl.second_settlement_outcome import load_frozen_model
from tools.second_settlement_counterfactual import write_exclusive_json
from tools.second_settlement_model_fit import fit_frozen_train_model
from tools.second_settlement_readout import load_verified_packet

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(ROOT), *args), check=True, text=True, capture_output=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--result-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "runs"):
        raise ValueError("frozen model must live under this checkout's ignored runs/")
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("model fit source checkout is dirty")
    source_commit = _git("rev-parse", "HEAD")
    source_tree = _git("rev-parse", "HEAD^{tree}")
    cases = load_verified_packet(
        args.packet,
        manifest_sha256=args.manifest_sha256,
        result_sha256=args.result_sha256,
    )
    bundle, report = fit_frozen_train_model(cases)
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("model fit source changed while reading TRAIN_FIT labels")
    output.mkdir(parents=True, exist_ok=False)
    write_exclusive_json(
        output / "FIT-INTENT.json",
        {
            "format": "second-settlement-fit-intent/1",
            "train_manifest_sha256": args.manifest_sha256,
            "train_result_sha256": args.result_sha256,
            "fit_source_commit": source_commit,
            "fit_source_tree": source_tree,
            "role": "TRAIN_FIT",
        },
    )
    model_sha = write_exclusive_json(output / "model.json", bundle)
    load_frozen_model(output / "model.json", expected_sha256=model_sha)
    report.update(
        {
            "train_manifest_sha256": args.manifest_sha256,
            "train_result_sha256": args.result_sha256,
            "fit_source_commit": source_commit,
            "fit_source_tree": source_tree,
            "fit_module_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "model_sha256": model_sha,
        }
    )
    report_sha = write_exclusive_json(output / "FIT-READOUT.json", report)
    print(
        json.dumps(
            {
                "selected_regularization": report["selected_regularization"],
                "model_sha256": model_sha,
                "fit_readout_sha256": report_sha,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
