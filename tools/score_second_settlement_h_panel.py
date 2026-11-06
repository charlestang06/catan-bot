"""Freeze an outcome-blind H pilot review packet and score sealed H panels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.run_second_settlement_h_panel import checkout_identity as _source_identity
from tools.second_settlement_counterfactual import read_verified_json, write_exclusive_json
from tools.second_settlement_h_readout import (
    freeze_h_blind_packet,
    load_verified_h_panel,
    score_h_confirmation,
    score_h_pilot,
    verify_h_blind_audit,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("blind-packet", "score"))
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--result-sha256")
    parser.add_argument("--blind-sha256")
    parser.add_argument("--audit-sha256")
    args = parser.parse_args(argv)
    packet = args.packet.resolve()
    commit, tree, files = _source_identity()
    manifest = read_verified_json(packet / "MANIFEST.json", args.manifest_sha256)
    role = manifest.get("role")
    if (
        manifest.get("format") != "second-settlement-h-panel/1"
        or role not in ("H_PILOT", "H_CONFIRMATION")
        or manifest.get("source_commit") != commit
        or manifest.get("source_tree") != tree
        or manifest.get("source_files_sha256") != files
    ):
        raise ValueError("H panel score source differs from the frozen runner manifest")
    if args.mode == "blind-packet":
        if (
            role != "H_PILOT"
            or args.result_sha256 is not None
            or args.blind_sha256 is not None
            or args.audit_sha256 is not None
        ):
            parser.error("blind-packet requires only a frozen H pilot public-root manifest")
        sha = freeze_h_blind_packet(packet, manifest_sha256=args.manifest_sha256)
        if _source_identity() != (commit, tree, files):
            raise ValueError("H panel score source changed while sealing public review packet")
        print(json.dumps({"mode": "blind-packet", "blind_packet_sha256": sha}, sort_keys=True))
        return 0
    if args.result_sha256 is None:
        parser.error("score requires --result-sha256")
    if role == "H_PILOT" and (args.blind_sha256 is None or args.audit_sha256 is None):
        parser.error("H pilot score requires --blind-sha256 and --audit-sha256")
    if role == "H_CONFIRMATION" and (
        args.blind_sha256 is not None or args.audit_sha256 is not None
    ):
        parser.error("H confirmation does not accept H pilot blind-review receipts")
    outcomes = load_verified_h_panel(
        packet, manifest_sha256=args.manifest_sha256, result_sha256=args.result_sha256
    )
    if role == "H_PILOT":
        blind_audit = verify_h_blind_audit(
            packet,
            manifest_sha256=args.manifest_sha256,
            blind_sha256=args.blind_sha256,
            audit_sha256=args.audit_sha256,
        )
        report = score_h_pilot(outcomes, blind_audit=blind_audit)
        output = packet / "H-PILOT-READOUT.json"
        report["blind_packet_sha256"] = args.blind_sha256
        report["blind_audit_sha256"] = args.audit_sha256
        report["blind_audit_learned_error_count"] = blind_audit["learned_error_count"]
    else:
        report = score_h_confirmation(outcomes)
        output = packet / "H-CONFIRMATION-READOUT.json"
    if _source_identity() != (commit, tree, files):
        raise ValueError("H panel score source changed while reading outcomes")
    report.update(
        {
            "role": role,
            "packet_manifest_sha256": args.manifest_sha256,
            "runner_result_sha256": args.result_sha256,
            "model_sha256": manifest["model_sha256"],
            "fit_readout_sha256": manifest["fit_readout_sha256"],
            "prior_gate_sha256": manifest["prior_gate_sha256"],
            "label_validation_readout_sha256": manifest["label_validation_readout_sha256"],
            "score_source_commit": commit,
            "score_source_tree": tree,
            "score_source_files_sha256": files,
        }
    )
    sha = write_exclusive_json(output, report)
    print(
        json.dumps(
            {"mode": "score", "role": role, "gate": report["gate"], "readout_sha256": sha},
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
