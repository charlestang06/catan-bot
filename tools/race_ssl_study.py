"""Capture and fit the race-to-ten self-supervised forecast on fixed board roles."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import torch

from colonist_rl import race_ssl, race_ssl_capture
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.race_ssl_capture import (
    DEV_BOARDS,
    PARENT_SHA256,
    TRAIN_BOARDS,
    capture_episode,
    load_frozen_parent,
    write_episode,
)
from colonist_rl.simulator import corrected_game

_PARENT = None


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temp.replace(path)


def _init_worker(parent_path):
    global _PARENT
    torch.set_num_threads(1)
    _PARENT = load_frozen_parent(parent_path)


def _capture_one(job):
    out, role, board, seat, arm = job
    path = Path(out) / role / f"{board}-{seat}-{arm}.json.gz"
    start = time.monotonic()
    episode = capture_episode(
        board,
        seat,
        arm,
        parent=_PARENT,
        audit=role in {"dev", "smoke"} and seat == board % 4 and arm == "raw",
    )
    write_episode(path, episode)
    return str(path.relative_to(out)), {
        "sha256": digest(path),
        "decisions": len(episode.rows),
        "forecast_rows": sum(row.targets is not None for row in episode.rows),
        "terminated": episode.terminated,
        "winner": episode.winner,
        "audit_cases": len(episode.audit),
        "seconds": round(time.monotonic() - start, 3),
    }


def capture(out: Path, parent_path: Path, workers: int, smoke: bool):
    if digest(parent_path) != PARENT_SHA256:
        raise ValueError("frozen student SHA-256 mismatch")
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "capture-manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"capture directory already has a manifest: {out}")
    roles = {"smoke": (7,)} if smoke else {"train": TRAIN_BOARDS, "dev": DEV_BOARDS}
    jobs = [
        (str(out), role, board, seat, arm)
        for role, boards in roles.items()
        for board in boards
        for seat in ((0, 3) if smoke else range(4))
        for arm in ("raw", "student")
    ]
    manifest = {
        "schema_version": 1,
        "roles": roles,
        "parent_sha256": PARENT_SHA256,
        "corrected_backend": corrected_game().backend_version,
        "topology_shim_sha256": topology_shim_sha256(),
        "capture_sources": {
            Path(module.__file__).name: digest(Path(module.__file__))
            for module in (race_ssl, race_ssl_capture)
        },
        "expected_episodes": len(jobs),
        "workers": workers,
    }
    write_json(manifest_path, manifest)
    start = time.monotonic()
    rows = {}
    with (
        (out / "capture-journal.jsonl").open("x", buffering=1) as journal,
        ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_worker,
            initargs=(parent_path,),
        ) as pool,
    ):
        for i, (name, row) in enumerate(pool.map(_capture_one, jobs), 1):
            rows[name] = row
            journal.write(json.dumps({"episode": name, **row}, sort_keys=True) + "\n")
            if i % 16 == 0 or i == len(jobs):
                print(f"captured {i}/{len(jobs)} episodes", flush=True)
    summary = {
        **manifest,
        "capture_manifest_sha256": digest(manifest_path),
        "episodes": {name: row["sha256"] for name, row in rows.items()},
        "resolved_episodes": sum(row["terminated"] for row in rows.values()),
        "decisions": sum(row["decisions"] for row in rows.values()),
        "forecast_rows": sum(row["forecast_rows"] for row in rows.values()),
        "audit_cases": sum(row["audit_cases"] for row in rows.values()),
        "seconds": round(time.monotonic() - start, 3),
    }
    write_json(out / "capture-summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("capture", "fit"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--parent", required=True, type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.stage == "capture":
        capture(args.out, args.parent, args.workers, args.smoke)
    else:
        from colonist_rl.race_ssl_model import fit_study

        fit_study(args.out, args.parent, smoke=args.smoke)


if __name__ == "__main__":
    main()
