"""Frozen, single-worker TRAIN feasibility for second-settlement outcomes.

Run as ``python -m tools.run_second_settlement_feasibility`` with PYTHONPATH=src:.
The exclusive role packet lives under this checkout's ignored ``runs/`` tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

from colonist_rl.engine_identity import BACKEND_VERSION, verify_engine_installation
from tools.second_settlement_counterfactual import read_verified_json
from tools.second_settlement_role import freeze_cases, run_verified_cases, verify_frozen_cases

ROOT = Path(__file__).resolve().parents[1]
ROLE = "TRAIN_FEASIBILITY"
SCHEDULE = tuple((board, seat) for board in range(157650000, 157650008) for seat in range(4))
WORLD_COUNT = 4
PLANNED_GAMES = 640
DEADLINE_SECONDS = 900
CLEARANCE_SHA256 = "627c5f7c89a61614f4b3296d739c94c00fec833bf016b2deb4591fe0e02b295e"
ARCHIVE_MANIFEST_SHA256 = "39a7cd47b66722ffca44143d6e863f5e1ae942cefcefd150f949cb82ac679058"
RAW_SHA256 = "70bb8ff3f32c669bddea39fca08c80b951d01514f14255dc85e35a8937cdf55a"
HEURISTIC_SHA256 = "6985a6dfef3535fd81b725aa500018ae625fa7a9bdb006345993bf6ff574a71f"
SOURCE_FILES = (
    "src/colonist_rl/second_settlement_outcome.py",
    "src/colonist_rl/public_turn_planner.py",
    "src/colonist_rl/opponents.py",
    "src/colonist_rl/simulator.py",
    "src/colonist_rl/contracts.py",
    "src/colonist_rl/board.py",
    "src/colonist_rl/engine_identity.py",
    "tools/second_settlement_counterfactual.py",
    "tools/second_settlement_role.py",
    "tools/run_second_settlement_feasibility.py",
)


def _git(*args: str) -> str:
    return subprocess.run(
        ("git", "-C", str(ROOT), *args), check=True, text=True, capture_output=True
    ).stdout.strip()


def checkout_identity() -> tuple[str, str, dict[str, str]]:
    """Prove executed bytes equal a clean committed source tree."""
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("opening source checkout is dirty or contains untracked files")
    commit = _git("rev-parse", "HEAD")
    tree = _git("rev-parse", "HEAD^{tree}")
    source_files = {
        path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in SOURCE_FILES
    }
    if source_files["src/colonist_rl/public_turn_planner.py"] != RAW_SHA256:
        raise ValueError("raw planner differs from the frozen protocol source")
    if source_files["src/colonist_rl/opponents.py"] != HEURISTIC_SHA256:
        raise ValueError("heuristic opponent differs from the frozen protocol source")
    identity = verify_engine_installation()
    if identity["backend_version"] != BACKEND_VERSION:
        raise ValueError("backend differs from the frozen protocol")
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("opening source changed during checkout identity verification")
    return commit, tree, source_files


def _check_clearance(directory: Path) -> None:
    for name, expected in (
        ("CLEARANCE.md", CLEARANCE_SHA256),
        ("ARCHIVE-MANIFEST.json", ARCHIVE_MANIFEST_SHA256),
    ):
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"fresh-seed clearance artifact {name} differs from audited bytes")


def _ignored_output(path: Path) -> Path:
    output = path.resolve()
    if not output.is_relative_to(ROOT / "runs"):
        raise ValueError("opening role packet must live under this checkout's ignored runs/")
    check = subprocess.run(("git", "-C", str(ROOT), "check-ignore", "-q", str(output)), check=False)
    if check.returncode != 0:
        raise ValueError("opening role packet path is not Git-ignored")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clearance-dir", type=Path, required=True)
    parser.add_argument(
        "--manifest-sha256", help="required in run mode; exact frozen manifest bytes"
    )
    args = parser.parse_args(argv)
    output = _ignored_output(args.output)
    _check_clearance(args.clearance_dir)
    commit, tree, files = checkout_identity()
    if args.mode == "freeze":
        if args.manifest_sha256 is not None:
            parser.error("freeze does not accept --manifest-sha256")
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
        if manifest["planned_games"] != PLANNED_GAMES:
            raise ValueError("frozen feasibility packet did not contain exactly 640 games")
        print(
            json.dumps(
                {
                    "role": ROLE,
                    "mode": "freeze",
                    "manifest_sha256": sha,
                    "cases": len(manifest["cases"]),
                    "planned_games": PLANNED_GAMES,
                    "source_commit": commit,
                    "source_tree": tree,
                },
                sort_keys=True,
            )
        )
        return 0
    if args.manifest_sha256 is None:
        parser.error("run requires --manifest-sha256")
    run_started = time.monotonic()
    manifest = read_verified_json(output / "MANIFEST.json", args.manifest_sha256)
    if (
        manifest.get("role") != ROLE
        or manifest.get("world_count") != WORLD_COUNT
        or manifest.get("schedule") != [list(item) for item in SCHEDULE]
        or manifest.get("planned_games") != PLANNED_GAMES
        or any(ref.get("candidate_count") != 5 for ref in manifest.get("cases", ()))
    ):
        raise ValueError("feasibility role packet differs from the 32-case/640-game schedule")
    cases = verify_frozen_cases(
        output,
        expected_manifest_sha256=args.manifest_sha256,
        source_commit=commit,
        source_tree=tree,
        source_files=files,
        clearance_sha256=CLEARANCE_SHA256,
        archive_manifest_sha256=ARCHIVE_MANIFEST_SHA256,
    )
    if len(cases) != len(SCHEDULE):
        raise ValueError("frozen feasibility role omitted a scheduled case")
    if checkout_identity() != (commit, tree, files):
        raise ValueError("opening source changed before first continuation")
    remaining_seconds = DEADLINE_SECONDS - (time.monotonic() - run_started)
    if remaining_seconds <= 0:
        raise TimeoutError("opening role deadline expired during pre-continuation verification")
    result = run_verified_cases(
        output / "run",
        cases=cases,
        role=ROLE,
        manifest_sha256=args.manifest_sha256,
        deadline_seconds=remaining_seconds,
    )
    print(
        json.dumps(
            {
                "role": ROLE,
                "mode": "run",
                "completed_games": result["completed_games"],
                "planned_games": PLANNED_GAMES,
                "elapsed_seconds": result["elapsed_seconds"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
