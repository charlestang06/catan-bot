"""Run the fresh LABEL_VALIDATION role after fitting and public choice freeze.

The 16-board public packet is captured only after an exact TRAIN_FIT model
receipt exists. Choice selection is sealed in CHOICES.json before the first
counterfactual continuation. One worker owns all 2,560 append-only games.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
from pathlib import Path

from colonist_rl.second_settlement_outcome import load_frozen_model
from tools.retired_opening_surrogate_rank import ARCHIVED_COMMIT, ARCHIVED_FILE_SHA256
from tools.run_second_settlement_feasibility import (
    ARCHIVE_MANIFEST_SHA256,
    CLEARANCE_SHA256,
    _check_clearance,
    _ignored_output,
)
from tools.run_second_settlement_feasibility import (
    checkout_identity as base_checkout_identity,
)
from tools.second_settlement_counterfactual import read_verified_json
from tools.second_settlement_role import freeze_cases, run_verified_cases, verify_frozen_cases
from tools.validate_second_settlement_model import verify_fit_receipt

ROOT = Path(__file__).resolve().parents[1]
ROLE = "LABEL_VALIDATION"
SCHEDULE = tuple((board, seat) for board in range(157650048, 157650064) for seat in range(4))
TRAIN_MANIFEST_SHA256 = "c0683ef86138d35f342dcfcb0ab4ee966271bcc78c0d8da3082f96fbb11bdc6a"
WORLD_COUNT = 8
PLANNED_GAMES = 2_560
DEADLINE_SECONDS = 3_600
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
_SOURCE_FILES = (
    "tools/run_second_settlement_validation.py",
    "tools/validate_second_settlement_model.py",
    "tools/second_settlement_validation.py",
    "tools/second_settlement_model_fit.py",
    "tools/retired_opening_surrogate_rank.py",
)


def checkout_identity() -> tuple[str, str, dict[str, str]]:
    """Bind every validation-specific source file to a clean committed tree."""
    commit, tree, files = base_checkout_identity()
    files.update(
        {
            relative: hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
            for relative in _SOURCE_FILES
        }
    )
    if base_checkout_identity()[:2] != (commit, tree):
        raise ValueError("LABEL_VALIDATION source changed during identity verification")
    return commit, tree, files


def verify_fit_gate(
    model_path: Path, model_sha256: str, fit_readout_path: Path, fit_readout_sha256: str
) -> dict:
    """Check the frozen model was fit on the exact fresh 40-board role."""
    try:
        bundle = read_verified_json(model_path, model_sha256)
        load_frozen_model(model_path, expected_sha256=model_sha256)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("LABEL_VALIDATION requires an exact frozen model") from exc
    try:
        report = verify_fit_receipt(
            fit_readout_path,
            expected_sha256=fit_readout_sha256,
            model_sha256=model_sha256,
            model_data_sha256=bundle["train_data_sha256"],
            model_regularization=bundle["regularization"],
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("LABEL_VALIDATION requires an exact fresh TRAIN_FIT receipt") from exc
    if (
        report.get("train_manifest_sha256") != TRAIN_MANIFEST_SHA256
        or _DIGEST.fullmatch(str(report.get("train_result_sha256"))) is None
        or _COMMIT.fullmatch(str(report.get("fit_source_commit"))) is None
        or _COMMIT.fullmatch(str(report.get("fit_source_tree"))) is None
        or report.get("fit_module_sha256")
        != hashlib.sha256((ROOT / "tools/fit_second_settlement_model.py").read_bytes()).hexdigest()
        or bundle.get("fit_seed") != 20261106
        or bundle.get("regularization") not in (1, 10, 100)
    ):
        raise ValueError("LABEL_VALIDATION requires the exact fresh TRAIN_FIT model provenance")
    return report


def verify_choices(
    packet: Path,
    manifest_sha256: str,
    model_sha256: str,
    choices_sha256: str,
    manifest: dict,
    cases: list,
    schedule: tuple[tuple[int, int], ...] | None = None,
) -> dict:
    """Validate all sealed public decisions before writing a single label."""
    if schedule is None:
        schedule = SCHEDULE
    if _DIGEST.fullmatch(choices_sha256) is None:
        raise ValueError("LABEL_VALIDATION choices SHA-256 must be exact")
    try:
        choices = read_verified_json(Path(packet) / "CHOICES.json", choices_sha256)
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("LABEL_VALIDATION sealed choices differ from supplied SHA-256") from exc
    if type(choices) is not dict:
        raise ValueError("LABEL_VALIDATION choices packet must be an object")
    rows = choices.get("choices")
    refs = manifest.get("cases")
    if (
        choices.get("format") != "second-settlement-validation-choices/1"
        or choices.get("role") != ROLE
        or choices.get("manifest_sha256") != manifest_sha256
        or choices.get("model_sha256") != model_sha256
        or _COMMIT.fullmatch(str(choices.get("choice_source_commit"))) is None
        or _COMMIT.fullmatch(str(choices.get("choice_source_tree"))) is None
        or choices.get("retired_source_commit") != ARCHIVED_COMMIT
        or choices.get("retired_source_sha256") != ARCHIVED_FILE_SHA256
        or type(rows) is not list
        or len(rows) != len(schedule)
        or type(refs) is not list
        or len(refs) != len(schedule)
        or len(cases) != len(schedule)
    ):
        raise ValueError("LABEL_VALIDATION choices metadata differs from frozen public role")
    for identity, ref, (root, receipt), row in zip(schedule, refs, cases, rows, strict=True):
        indices = list(root.candidate_indices)
        if (
            type(row) is not dict
            or (root.board_seed, root.focal_seat) != identity
            or (row.get("board_seed"), row.get("focal_seat")) != identity
            or row.get("case_sha256") != ref.get("sha256")
            or row.get("public_observation_sha256") != receipt["public_observation_sha256"]
            or row.get("candidate_indices") != indices
            or row.get("raw_index") != root.raw_index
            or any(
                type(row.get(key)) is not int or row[key] not in indices
                for key in ("learned_index", "h_production_index", "retired_surrogate_index")
            )
            or type(row.get("learned_selection_seconds")) not in (int, float)
            or not math.isfinite(row["learned_selection_seconds"])
            or row["learned_selection_seconds"] < 0
        ):
            raise ValueError("LABEL_VALIDATION choices differ from original public case/menu")
    if (Path(packet) / "run").exists():
        raise ValueError("LABEL_VALIDATION choices must precede every outcome continuation")
    return choices


def _require_manifest(manifest: dict, *, commit: str, tree: str, files: dict) -> None:
    if (
        type(manifest) is not dict
        or manifest.get("format") != "second-settlement-role/1"
        or manifest.get("role") != ROLE
        or manifest.get("world_count") != WORLD_COUNT
        or manifest.get("schedule") != [list(pair) for pair in SCHEDULE]
        or manifest.get("planned_games") != PLANNED_GAMES
        or manifest.get("source_commit") != commit
        or manifest.get("source_tree") != tree
        or manifest.get("source_files_sha256") != files
        or manifest.get("clearance_sha256") != CLEARANCE_SHA256
        or manifest.get("archive_manifest_sha256") != ARCHIVE_MANIFEST_SHA256
        or type(manifest.get("cases")) is not list
        or len(manifest["cases"]) != len(SCHEDULE)
        or any(ref.get("candidate_count") != 5 for ref in manifest["cases"])
    ):
        raise ValueError("LABEL_VALIDATION packet differs from frozen 16-board/2560-game role")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clearance-dir", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--fit-readout", type=Path, required=True)
    parser.add_argument("--fit-readout-sha256", required=True)
    parser.add_argument("--manifest-sha256", help="required for run; exact public packet")
    parser.add_argument("--choices-sha256", help="required for run; sealed public decisions")
    args = parser.parse_args(argv)
    output = _ignored_output(args.output)
    _check_clearance(args.clearance_dir)
    commit, tree, files = checkout_identity()
    verify_fit_gate(args.model, args.model_sha256, args.fit_readout, args.fit_readout_sha256)
    if args.mode == "freeze":
        if args.manifest_sha256 is not None or args.choices_sha256 is not None:
            parser.error("freeze does not read validation outcome or choices hashes")
        sha = freeze_cases(
            output,
            schedule=SCHEDULE,
            role=ROLE,
            world_count=WORLD_COUNT,
            source_commit=commit,
            source_tree=tree,
            source_files=files,
            clearance_sha256=CLEARANCE_SHA256,
            archive_manifest_sha256=ARCHIVE_MANIFEST_SHA256,
        )
        manifest = read_verified_json(output / "MANIFEST.json", sha)
        _require_manifest(manifest, commit=commit, tree=tree, files=files)
        print(
            json.dumps(
                {"mode": "freeze", "manifest_sha256": sha, "planned_games": PLANNED_GAMES},
                sort_keys=True,
            )
        )
        return 0
    if args.manifest_sha256 is None or args.choices_sha256 is None:
        parser.error("run requires --manifest-sha256 and --choices-sha256")
    started = time.monotonic()
    manifest = read_verified_json(output / "MANIFEST.json", args.manifest_sha256)
    _require_manifest(manifest, commit=commit, tree=tree, files=files)
    cases = verify_frozen_cases(
        output,
        expected_manifest_sha256=args.manifest_sha256,
        source_commit=commit,
        source_tree=tree,
        source_files=files,
        clearance_sha256=CLEARANCE_SHA256,
        archive_manifest_sha256=ARCHIVE_MANIFEST_SHA256,
    )
    verify_choices(
        output,
        args.manifest_sha256,
        args.model_sha256,
        args.choices_sha256,
        manifest,
        cases,
    )
    if checkout_identity() != (commit, tree, files):
        raise ValueError("LABEL_VALIDATION source changed before first outcome")
    remaining = DEADLINE_SECONDS - (time.monotonic() - started)
    if remaining <= 0:
        raise TimeoutError("LABEL_VALIDATION deadline expired during pre-continuation verification")
    result = run_verified_cases(
        output / "run",
        cases=cases,
        role=ROLE,
        manifest_sha256=args.manifest_sha256,
        deadline_seconds=remaining,
        choices_sha256=args.choices_sha256,
    )
    print(
        json.dumps(
            {
                "mode": "run",
                "completed_games": result["completed_games"],
                "planned_games": PLANNED_GAMES,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
