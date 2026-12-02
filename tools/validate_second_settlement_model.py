"""Seal public model choices before LABEL_VALIDATION, then score fresh labels."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from colonist_rl.second_settlement_outcome import load_frozen_model
from tools.retired_opening_surrogate_rank import ARCHIVED_COMMIT, ARCHIVED_FILE_SHA256
from tools.second_settlement_counterfactual import read_verified_json, write_exclusive_json
from tools.second_settlement_readout import load_verified_packet
from tools.second_settlement_validation import freeze_public_choices, score_frozen_validation

ROOT = Path(__file__).resolve().parents[1]
SCHEDULE = tuple((board, seat) for board in range(157650048, 157650064) for seat in range(4))


def _git(*args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(ROOT), *args), check=True, capture_output=True, text=True
    ).stdout.strip()


def verify_fit_receipt(
    path: Path,
    *,
    expected_sha256: str,
    model_sha256: str,
    model_data_sha256: str,
    model_regularization: int,
) -> dict:
    report = read_verified_json(path, expected_sha256)
    if (
        report.get("format") != "second-settlement-train-fit/1"
        or report.get("board_count") != 40
        or report.get("case_count") != 160
        or report.get("matched_games") != 6400
        or report.get("model_sha256") != model_sha256
        or report.get("train_data_sha256") != model_data_sha256
        or report.get("selected_regularization") != model_regularization
    ):
        raise ValueError("FIT receipt or model identity differs from frozen TRAIN_FIT")
    return report


def _source_identity() -> tuple[str, str]:
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("label-validation choice/scorer source is dirty")
    return _git("rev-parse", "HEAD"), _git("rev-parse", "HEAD^{tree}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze-choices", "score"))
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--fit-readout", type=Path, required=True)
    parser.add_argument("--fit-readout-sha256", required=True)
    parser.add_argument("--choices-sha256", help="required when scoring")
    parser.add_argument("--result-sha256", help="required when scoring")
    args = parser.parse_args(argv)
    packet = args.packet.resolve()
    commit, tree = _source_identity()
    bundle = read_verified_json(args.model, args.model_sha256)
    model = load_frozen_model(args.model, expected_sha256=args.model_sha256)
    verify_fit_receipt(
        args.fit_readout,
        expected_sha256=args.fit_readout_sha256,
        model_sha256=args.model_sha256,
        model_data_sha256=bundle["train_data_sha256"],
        model_regularization=bundle["regularization"],
    )
    manifest = read_verified_json(packet / "MANIFEST.json", args.manifest_sha256)
    if (
        manifest.get("role") != "LABEL_VALIDATION"
        or manifest.get("schedule") != [list(identity) for identity in SCHEDULE]
        or manifest.get("planned_games") != 2560
    ):
        raise ValueError("LABEL_VALIDATION packet differs from its fresh fixed role")
    if args.mode == "freeze-choices":
        if args.choices_sha256 is not None or args.result_sha256 is not None:
            parser.error("freeze-choices does not read outcome or prior choice hashes")
        sha = freeze_public_choices(
            packet,
            manifest_sha256=args.manifest_sha256,
            model=model,
            model_sha256=args.model_sha256,
            schedule=SCHEDULE,
            output=packet / "CHOICES.json",
            source_commit=commit,
            source_tree=tree,
        )
        if _source_identity() != (commit, tree):
            raise ValueError("label-validation choice source changed during freeze")
        print(json.dumps({"mode": "freeze-choices", "choices_sha256": sha}, sort_keys=True))
        return 0
    if args.choices_sha256 is None or args.result_sha256 is None:
        parser.error("score requires --choices-sha256 and --result-sha256")
    choice_packet = read_verified_json(packet / "CHOICES.json", args.choices_sha256)
    intent_path = packet / "run" / "RUN-INTENT.json"
    intent_sha = hashlib.sha256(intent_path.read_bytes()).hexdigest()
    intent = read_verified_json(intent_path, intent_sha)
    if (
        choice_packet.get("format") != "second-settlement-validation-choices/1"
        or choice_packet.get("role") != "LABEL_VALIDATION"
        or choice_packet.get("manifest_sha256") != args.manifest_sha256
        or choice_packet.get("model_sha256") != args.model_sha256
        or choice_packet.get("choice_source_commit") != commit
        or choice_packet.get("choice_source_tree") != tree
        or choice_packet.get("retired_source_commit") != ARCHIVED_COMMIT
        or choice_packet.get("retired_source_sha256") != ARCHIVED_FILE_SHA256
        or len(choice_packet.get("choices", ())) != len(SCHEDULE)
        or intent.get("choices_sha256") != args.choices_sha256
    ):
        raise ValueError("LABEL_VALIDATION choices were not sealed into the outcome run")
    case_shas = {(ref["board_seed"], ref["focal_seat"]): ref["sha256"] for ref in manifest["cases"]}
    if any(
        choice.get("case_sha256")
        != case_shas.get((choice.get("board_seed"), choice.get("focal_seat")))
        for choice in choice_packet["choices"]
    ):
        raise ValueError("sealed public choices differ from the frozen case files")
    cases = load_verified_packet(
        packet,
        manifest_sha256=args.manifest_sha256,
        result_sha256=args.result_sha256,
    )
    report = score_frozen_validation(cases, tuple(choice_packet["choices"]))
    if _source_identity() != (commit, tree):
        raise ValueError("label-validation score source changed while reading outcomes")
    report.update(
        {
            "packet_manifest_sha256": args.manifest_sha256,
            "runner_result_sha256": args.result_sha256,
            "choices_sha256": args.choices_sha256,
            "model_sha256": args.model_sha256,
            "fit_readout_sha256": args.fit_readout_sha256,
            "score_source_commit": commit,
            "score_source_tree": tree,
        }
    )
    sha = write_exclusive_json(packet / "LABEL-VALIDATION-READOUT.json", report)
    print(
        json.dumps(
            {
                "mode": "score",
                "gate": report["gate"],
                "learned_minus_raw_net_wins": report["learned_minus_raw_net_wins"],
                "readout_sha256": sha,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
