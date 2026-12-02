"""Freeze and verify public opening-root packets before outcome continuations."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path

from tools.second_settlement_counterfactual import (
    OpeningRoot,
    capture_second_root,
    freeze_case_receipt,
    read_verified_json,
    run_candidate_world,
    sample_root_world,
    verify_case_receipt,
    write_exclusive_json,
)

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
_ROLE_WORLDS = {"TRAIN_FEASIBILITY": 4, "TRAIN_FIT": 8, "LABEL_VALIDATION": 8}
_ROLE_LIMITS = {
    "TRAIN_FEASIBILITY": (900, 1),
    "TRAIN_FIT": (7200, 2),
    "LABEL_VALIDATION": (3600, 2),
}


def _validate_identity(
    *, role, world_count, source_commit, source_tree, clearance_sha256, archive_manifest_sha256
):
    if role not in _ROLE_WORLDS or world_count != _ROLE_WORLDS[role]:
        raise ValueError("opening role/world count disagree with the frozen protocol")
    if any(_COMMIT.fullmatch(value) is None for value in (source_commit, source_tree)):
        raise ValueError("source commit/tree must be exact lowercase Git object ids")
    if _DIGEST.fullmatch(clearance_sha256) is None:
        raise ValueError("clearance SHA-256 must be an exact lowercase digest")
    if archive_manifest_sha256 is not None and _DIGEST.fullmatch(archive_manifest_sha256) is None:
        raise ValueError("archive manifest SHA-256 must be an exact lowercase digest")


def _schedule(pairs: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    frozen = tuple(pairs)
    if not frozen or len(frozen) != len(set(frozen)):
        raise ValueError("opening cases must be nonempty and unique")
    if any(
        type(board) is not int or board < 0 or type(seat) is not int or seat not in range(4)
        for board, seat in frozen
    ):
        raise ValueError("opening case identity must be a logical board and seat")
    return frozen


def freeze_cases(
    output: Path,
    *,
    schedule: Iterable[tuple[int, int]],
    role: str,
    world_count: int,
    source_commit: str,
    source_tree: str,
    clearance_sha256: str,
    archive_manifest_sha256: str | None = None,
    source_files: dict[str, str] | None = None,
) -> str:
    """Create one exclusive role packet; each case contains public facts only."""
    _validate_identity(
        role=role,
        world_count=world_count,
        source_commit=source_commit,
        source_tree=source_tree,
        clearance_sha256=clearance_sha256,
        archive_manifest_sha256=archive_manifest_sha256,
    )
    cases = _schedule(schedule)
    files = dict(source_files or {})
    if any(_DIGEST.fullmatch(sha) is None for sha in files.values()):
        raise ValueError("source file SHA-256 must be an exact lowercase digest")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    (output / "cases").mkdir()
    refs = []
    for board_seed, focal_seat in cases:
        root = capture_second_root(board_seed, focal_seat)
        receipt = freeze_case_receipt(root, role=role, world_count=world_count)
        relative = f"cases/{board_seed}-{focal_seat}.json"
        sha = write_exclusive_json(output / relative, receipt)
        refs.append(
            {
                "board_seed": board_seed,
                "focal_seat": focal_seat,
                "path": relative,
                "sha256": sha,
                "candidate_count": len(root.candidate_indices),
            }
        )
    manifest = {
        "format": "second-settlement-role/1",
        "role": role,
        "world_count": world_count,
        "schedule": [[board, seat] for board, seat in cases],
        "source_commit": source_commit,
        "source_tree": source_tree,
        "source_files_sha256": files,
        "clearance_sha256": clearance_sha256,
        "archive_manifest_sha256": archive_manifest_sha256,
        "backend": "Catanatron 3.3.0+git.82aae93ab1f7c267218be0566df573ce477ec3d8",
        "backend_seed_offset": 1,
        "opponent_policy_seed": "logical_board_seed + absolute_seat",
        "focal_policy": "PublicTurnPlannerPolicy() default, gain_margin_micro=250000",
        "domestic_offers": False,
        "max_steps": 20000,
        "role_wall_cap_seconds": _ROLE_LIMITS[role][0],
        "worker_cap": _ROLE_LIMITS[role][1],
        "world_seed_domain": "second-settlement-outcome/1|20261106|role|board|seat|slot|world",
        "chance_seed_domain": "second-settlement-outcome/1|20261106|role|board|seat|slot|chance",
        "cases": refs,
        "planned_games": sum(ref["candidate_count"] * world_count for ref in refs),
    }
    return write_exclusive_json(output / "MANIFEST.json", manifest)


def verify_frozen_cases(
    output: Path,
    *,
    expected_manifest_sha256: str,
    source_commit: str,
    source_tree: str,
    clearance_sha256: str,
    archive_manifest_sha256: str | None = None,
    source_files: dict[str, str] | None = None,
) -> list[tuple[OpeningRoot, dict]]:
    """Recreate and check every public case before the first continuation."""
    output = Path(output)
    manifest = read_verified_json(output / "MANIFEST.json", expected_manifest_sha256)
    if type(manifest) is not dict or manifest.get("format") != "second-settlement-role/1":
        raise ValueError("invalid opening role manifest")
    role = manifest.get("role")
    world_count = manifest.get("world_count")
    _validate_identity(
        role=role,
        world_count=world_count,
        source_commit=source_commit,
        source_tree=source_tree,
        clearance_sha256=clearance_sha256,
        archive_manifest_sha256=archive_manifest_sha256,
    )
    if any(
        manifest.get(key) != value
        for key, value in (
            ("source_commit", source_commit),
            ("source_tree", source_tree),
            ("source_files_sha256", dict(source_files or {})),
            ("clearance_sha256", clearance_sha256),
            ("archive_manifest_sha256", archive_manifest_sha256),
            ("backend_seed_offset", 1),
            ("opponent_policy_seed", "logical_board_seed + absolute_seat"),
            ("domestic_offers", False),
            ("max_steps", 20000),
            ("role_wall_cap_seconds", _ROLE_LIMITS[role][0]),
            ("worker_cap", _ROLE_LIMITS[role][1]),
        )
    ):
        raise ValueError("opening role manifest source or mechanics identity differs")
    schedule = _schedule(tuple(tuple(case) for case in manifest.get("schedule", ())))
    refs = manifest.get("cases")
    if type(refs) is not list or len(refs) != len(schedule):
        raise ValueError("opening role manifest cases disagree with schedule")
    frozen = []
    total = 0
    for (board_seed, focal_seat), ref in zip(schedule, refs, strict=True):
        relative = f"cases/{board_seed}-{focal_seat}.json"
        if (
            type(ref) is not dict
            or ref.get("board_seed") != board_seed
            or ref.get("focal_seat") != focal_seat
            or ref.get("path") != relative
        ):
            raise ValueError("opening case reference differs from the frozen schedule")
        receipt = read_verified_json(output / relative, ref.get("sha256"))
        root = capture_second_root(board_seed, focal_seat)
        verify_case_receipt(root, receipt)
        if len(root.candidate_indices) != ref.get("candidate_count"):
            raise ValueError("opening candidate count differs from the frozen manifest")
        total += len(root.candidate_indices) * world_count
        frozen.append((root, receipt))
    if total != manifest.get("planned_games"):
        raise ValueError("opening planned game count differs from the frozen cases")
    return frozen


def run_verified_cases(
    output: Path,
    *,
    cases: list[tuple[OpeningRoot, dict]],
    role: str,
    manifest_sha256: str,
    deadline_seconds: float,
    choices_sha256: str | None = None,
) -> dict:
    """Write each complete game exactly once, or preserve a partial failure."""
    if (
        _DIGEST.fullmatch(manifest_sha256) is None
        or role not in _ROLE_WORLDS
        or not cases
        or not math.isfinite(deadline_seconds)
        or deadline_seconds <= 0
    ):
        raise ValueError("invalid frozen role run identity or deadline")
    if role == "LABEL_VALIDATION":
        if choices_sha256 is None or _DIGEST.fullmatch(choices_sha256) is None:
            raise ValueError("LABEL_VALIDATION requires sealed public choices SHA-256")
    elif choices_sha256 is not None:
        raise ValueError("sealed public choices apply only to LABEL_VALIDATION")
    if len({(root.board_seed, root.focal_seat) for root, _ in cases}) != len(cases):
        raise ValueError("duplicate opening case in verified role")
    for root, receipt in cases:
        if (
            receipt.get("role") != role
            or len(receipt.get("seed_pairs_hex", ())) != _ROLE_WORLDS[role]
        ):
            raise ValueError("opening case differs from frozen role/world count")
        verify_case_receipt(root, receipt)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    (output / "games").mkdir()
    started = time.monotonic()
    deadline = started + deadline_seconds
    planned = sum(len(root.candidate_indices) * _ROLE_WORLDS[role] for root, _ in cases)
    intent = {
        "format": "second-settlement-run-intent/1",
        "role": role,
        "manifest_sha256": manifest_sha256,
        "deadline_seconds": deadline_seconds,
        "planned_games": planned,
        "case_count": len(cases),
        "worker_count": 1,
    }
    if choices_sha256 is not None:
        intent["choices_sha256"] = choices_sha256
    write_exclusive_json(output / "RUN-INTENT.json", intent)
    refs: list[dict] = []
    current = None
    try:
        for root, receipt in cases:
            for slot, seeds in enumerate(receipt["seed_pairs_hex"]):
                current = (root.board_seed, root.focal_seat, slot, None)
                if time.monotonic() >= deadline:
                    raise TimeoutError("opening role deadline expired before world sampling")
                world_seed, chance_seed = (int(value, 16) for value in seeds)
                world = sample_root_world(
                    root, slot=slot, world_seed=world_seed, chance_seed=chance_seed
                )
                if time.monotonic() >= deadline:
                    raise TimeoutError("opening role deadline expired after world sampling")
                for root_index in root.candidate_indices:
                    current = (root.board_seed, root.focal_seat, slot, root_index)
                    outcome = run_candidate_world(root, world, root_index, deadline=deadline)
                    if time.monotonic() >= deadline:
                        raise TimeoutError("opening role deadline expired after continuation")
                    if (
                        not outcome.resolved
                        or outcome.root_index != root_index
                        or outcome.world_slot != slot
                    ):
                        raise ValueError("opening outcome identity or resolution mismatch")
                    relative = f"games/{root.board_seed}-{root.focal_seat}-{slot}-{root_index}.json"
                    row = {
                        "format": "second-settlement-game/1",
                        "role": role,
                        "manifest_sha256": manifest_sha256,
                        "board_seed": root.board_seed,
                        "focal_seat": root.focal_seat,
                        "world_slot": slot,
                        "root_index": root_index,
                        "public_observation_sha256": receipt["public_observation_sha256"],
                        "world_seed_hex": seeds[0],
                        "chance_seed_hex": seeds[1],
                        "outcome": asdict(outcome),
                    }
                    sha = write_exclusive_json(output / relative, row)
                    refs.append({"path": relative, "sha256": sha})
        if len(refs) != planned:
            raise ValueError("opening run completed an unexpected number of games")
    except BaseException as exc:
        write_exclusive_json(
            output / "FAILED.json",
            {
                "format": "second-settlement-run-failure/1",
                "role": role,
                "manifest_sha256": manifest_sha256,
                "planned_games": planned,
                "completed_games": len(refs),
                "games": refs,
                "current": current,
                "elapsed_seconds": time.monotonic() - started,
                "exception_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise
    result = {
        "format": "second-settlement-run-result/1",
        "role": role,
        "manifest_sha256": manifest_sha256,
        "planned_games": planned,
        "completed_games": len(refs),
        "elapsed_seconds": time.monotonic() - started,
        "games": refs,
    }
    write_exclusive_json(output / "RESULT.json", result)
    return result
