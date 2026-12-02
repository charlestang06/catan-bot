"""Capture and evaluate paired trade/BUY action effects on whole-board roles."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl import race_action_effects as effects
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.simulator import corrected_game


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n")
    temp.replace(path)


def _capture_job(job):
    out, role, board, seat, replicates = job
    path = Path(out) / role / f"{board}.json"
    start = time.monotonic()
    packet = effects.capture_board(board, seat, replicates)
    write_json(path, packet)
    return {
        "path": str(path.relative_to(out)),
        "sha256": digest(path),
        "cases": len(packet["cases"]),
        "seconds": round(time.monotonic() - start, 3),
    }


def capture(out: Path, workers: int, replicates: int, smoke: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "capture-manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"capture directory already has a manifest: {out}")
    jobs = (("smoke", 7, 0),) if smoke else effects.board_jobs()
    for role, _, _ in jobs:
        (out / role).mkdir(exist_ok=True)
    manifest = {
        "schema_version": 1,
        "jobs": jobs,
        "workers": workers,
        "replicates": replicates,
        "quota_per_candidate_kind": effects.CASES_PER_KIND,
        "corrected_backend": corrected_game().backend_version,
        "topology_shim_sha256": topology_shim_sha256(),
        "capture_source_sha256": digest(Path(effects.__file__)),
    }
    write_json(manifest_path, manifest)
    start = time.monotonic()
    with (
        (out / "capture-journal.jsonl").open("x", buffering=1) as journal,
        ProcessPoolExecutor(max_workers=workers) as pool,
    ):
        results = []
        for row in pool.map(
            _capture_job, ((str(out), role, board, seat, replicates) for role, board, seat in jobs)
        ):
            results.append(row)
            journal.write(json.dumps(row, allow_nan=False) + "\n")
            print(
                f"captured {len(results)}/{len(jobs)} {row['path']} ({row['cases']} cases)",
                flush=True,
            )
    write_json(
        out / "capture-summary.json",
        {
            **manifest,
            "capture_manifest_sha256": digest(manifest_path),
            "boards": results,
            "seconds": round(time.monotonic() - start, 3),
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("capture", "fit"))
    parser.add_argument("--out", type=Path, default=Path("runs/first-wave/effects"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--replicates", type=int, choices=range(1, 17), default=effects.REPLICATES)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.stage == "capture":
        capture(args.out, args.workers, args.replicates, args.smoke)
    else:
        from colonist_rl.race_action_effects_fit import fit_study

        fit_study(args.out)


if __name__ == "__main__":
    main()
