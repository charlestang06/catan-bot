"""Two-worker, append-only TRAIN_FIT counterfactual role for second settlements.

Freeze the 40-board public packet before starting any continuation. Workers own
disjoint whole boards and write separate journals; the parent verifies and
flattens only complete worker results for the unchanged outcome readout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

from tools.run_second_settlement_feasibility import (
    _check_clearance,
    _ignored_output,
)
from tools.run_second_settlement_feasibility import (
    checkout_identity as base_checkout_identity,
)
from tools.second_settlement_counterfactual import (
    read_verified_json,
    write_exclusive_json,
)
from tools.second_settlement_role import freeze_cases, run_verified_cases, verify_frozen_cases

ROOT = Path(__file__).resolve().parents[1]
ROLE = "TRAIN_FIT"
BOARD_START = 157650008
BOARD_STOP = 157650048
SCHEDULE = tuple((board, seat) for board in range(BOARD_START, BOARD_STOP) for seat in range(4))
WORLD_COUNT = 8
PLANNED_GAMES = 6_400
WORKER_COUNT = 2
DEADLINE_SECONDS = 7_200
RSS_LIMIT_BYTES = 2 * 1024**3
CLEARANCE_SHA256 = "627c5f7c89a61614f4b3296d739c94c00fec833bf016b2deb4591fe0e02b295e"
ARCHIVE_MANIFEST_SHA256 = "39a7cd47b66722ffca44143d6e863f5e1ae942cefcefd150f949cb82ac679058"
FEASIBILITY_READOUT_SHA256 = "7bea0f4ba877f2deb1e075ec0f438605fa464ec066b6df57e1f905fa96f0dffb"
FEASIBILITY_MANIFEST_SHA256 = "3a64bc149dde5cba8ff9b486e1fedc93e1526a9f8e89f9bee17b653059c73d26"
FEASIBILITY_RESULT_SHA256 = "80626a279da034c37d2d3f58e54919b906c0b53f12a54c12cbd7cbc772e8610a"
FEASIBILITY_READOUT_COMMIT = "f7dbe20cee817edd6224e058c9d5ca4cef2611b6"


def checkout_identity() -> tuple[str, str, dict[str, str]]:
    """Bind this launcher in addition to the frozen raw/H/engine source."""
    commit, tree, files = base_checkout_identity()
    files["tools/run_second_settlement_fit.py"] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    status = subprocess.run(
        ("git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=normal"),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    if status:
        raise ValueError("TRAIN_FIT source checkout changed during identity verification")
    return commit, tree, files


def _partition_cases(cases, worker_index: int):
    if type(worker_index) is not int or worker_index not in range(WORKER_COUNT):
        raise ValueError("TRAIN_FIT worker index must be zero or one")
    return [
        (root, receipt)
        for root, receipt in cases
        if (root.board_seed - BOARD_START) % WORKER_COUNT == worker_index
    ]


def _expected_game_paths(cases) -> set[str]:
    return {
        f"games/{root.board_seed}-{root.focal_seat}-{slot}-{index}.json"
        for root, _ in cases
        for slot in range(WORLD_COUNT)
        for index in root.candidate_indices
    }


def _peak_rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def _check_feasibility_gate(path: Path) -> None:
    """Refuse FIT boards unless the exact independent TRAIN gate passed."""
    report = read_verified_json(path, FEASIBILITY_READOUT_SHA256)
    headroom = report.get("headroom")
    if (
        report.get("format") != "second-settlement-feasibility-readout/1"
        or report.get("gate") != "CONTINUE_NORMAL"
        or report.get("packet_manifest_sha256") != FEASIBILITY_MANIFEST_SHA256
        or report.get("runner_result_sha256") != FEASIBILITY_RESULT_SHA256
        or report.get("readout_source_commit") != FEASIBILITY_READOUT_COMMIT
        or type(headroom) is not dict
        or headroom.get("roots", 0) < 8
        or headroom.get("boards", 0) < 4
    ):
        raise ValueError("TRAIN_FIT requires the exact positive feasibility gate receipt")


def _rss_bytes(pid: int) -> int:
    probe = subprocess.run(
        ("ps", "-o", "rss=", "-p", str(pid)), capture_output=True, text=True, check=False
    )
    if probe.returncode != 0 or not probe.stdout.strip():
        return 0
    try:
        return int(probe.stdout.strip().split()[0]) * 1024
    except ValueError as exc:
        raise ValueError("cannot read TRAIN_FIT worker RSS") from exc


def _require_fit_manifest(manifest: dict, *, commit: str, tree: str, files: dict) -> None:
    if (
        manifest.get("format") != "second-settlement-role/1"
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
        raise ValueError("TRAIN_FIT role packet differs from the frozen 40-board/6400-game role")


def _merge_worker_runs(
    run: Path,
    *,
    manifest_sha256: str,
    expected_paths: set[str],
    worker_count: int = WORKER_COUNT,
) -> dict:
    """Verify and hard-link complete per-worker journals into one readout path."""
    if type(worker_count) is not int or worker_count < 1:
        raise ValueError("at least one TRAIN_FIT worker is required")
    if not (run / "games").is_dir():
        raise ValueError("shared TRAIN_FIT game journal directory is missing")
    refs = []
    seen = set()
    workers = []
    for worker_index in range(worker_count):
        worker = run / "workers" / str(worker_index)
        source = worker / "RESULT.json"
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        result = read_verified_json(source, digest)
        local_refs = result.get("games")
        if (
            result.get("format") != "second-settlement-run-result/1"
            or result.get("role") != ROLE
            or result.get("manifest_sha256") != manifest_sha256
            or type(local_refs) is not list
            or result.get("completed_games") != result.get("planned_games")
            or result.get("completed_games") != len(local_refs)
            or (worker / "FAILED.json").exists()
        ):
            raise ValueError("TRAIN_FIT worker result is incomplete or differs from the role")
        for ref in local_refs:
            if type(ref) is not dict or set(ref) != {"path", "sha256"}:
                raise ValueError("TRAIN_FIT worker game reference is malformed")
            relative = ref["path"]
            if (
                type(relative) is not str
                or relative not in expected_paths
                or relative in seen
                or not relative.startswith("games/")
                or "/" in relative[len("games/") :]
            ):
                raise ValueError("TRAIN_FIT worker journal is duplicate or outside its role")
            read_verified_json(worker / relative, ref["sha256"])
            seen.add(relative)
            refs.append(ref)
        rss_file = run / "workers" / f"{worker_index}-PEAK-RSS.json"
        rss_digest = hashlib.sha256(rss_file.read_bytes()).hexdigest()
        rss = read_verified_json(rss_file, rss_digest)
        if (
            rss.get("format") != "second-settlement-fit-worker-rss/1"
            or rss.get("worker_index") != worker_index
            or rss.get("manifest_sha256") != manifest_sha256
            or rss.get("rss_limit_bytes") != RSS_LIMIT_BYTES
            or type(rss.get("peak_rss_bytes")) is not int
            or not 0 < rss["peak_rss_bytes"] <= RSS_LIMIT_BYTES
        ):
            raise ValueError("TRAIN_FIT worker peak RSS receipt is missing or exceeds the limit")
        workers.append(
            {
                "worker_index": worker_index,
                "result_sha256": digest,
                "peak_rss_sha256": rss_digest,
                "peak_rss_bytes": rss["peak_rss_bytes"],
                "completed_games": len(local_refs),
                "elapsed_seconds": result.get("elapsed_seconds"),
            }
        )
    if seen != expected_paths:
        raise ValueError("TRAIN_FIT worker results omitted a frozen candidate/world journal")
    for ref in sorted(refs, key=lambda item: item["path"]):
        name = ref["path"]
        board = int(name[len("games/") :].split("-", 1)[0])
        owner = (board - BOARD_START) % WORKER_COUNT
        source = run / "workers" / str(owner) / name
        destination = run / name
        if not source.is_file():
            raise ValueError("TRAIN_FIT journal is absent from its whole-board worker")
        os.link(source, destination)
        if hashlib.sha256(destination.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("TRAIN_FIT flattened game journal SHA-256 differs")
    return {
        "format": "second-settlement-run-result/1",
        "role": ROLE,
        "manifest_sha256": manifest_sha256,
        "planned_games": len(expected_paths),
        "completed_games": len(refs),
        "games": sorted(refs, key=lambda item: item["path"]),
        "worker_results": workers,
    }


def _terminate_workers(processes: list[subprocess.Popen]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        if process.poll() is None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def _run_workers(
    output: Path,
    *,
    clearance_dir: Path,
    feasibility_readout: Path,
    manifest_sha256: str,
    intent_sha256: str,
    deadline: float,
) -> dict:
    run = output / "run"
    processes = []
    logs = []
    observed_peak = [0] * WORKER_COUNT
    try:
        for worker_index in range(WORKER_COUNT):
            log = (run / "workers" / f"{worker_index}.log").open("xb")
            logs.append(log)
            command = (
                sys.executable,
                "-m",
                "tools.run_second_settlement_fit",
                "worker",
                "--output",
                str(output),
                "--clearance-dir",
                str(clearance_dir),
                "--feasibility-readout",
                str(feasibility_readout),
                "--manifest-sha256",
                manifest_sha256,
                "--intent-sha256",
                intent_sha256,
                "--worker-index",
                str(worker_index),
                "--deadline-monotonic",
                repr(deadline),
            )
            environment = os.environ.copy()
            environment["PYTHONPATH"] = os.pathsep.join((str(ROOT / "src"), str(ROOT)))
            for name in (
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS",
                "NUMEXPR_NUM_THREADS",
            ):
                environment[name] = "1"
            processes.append(
                subprocess.Popen(command, cwd=ROOT, env=environment, stdout=log, stderr=log)
            )
        while True:
            statuses = [process.poll() for process in processes]
            if any(status is not None and status != 0 for status in statuses):
                raise RuntimeError(f"TRAIN_FIT worker failed; exit statuses {statuses}")
            for worker_index, process in enumerate(processes):
                if statuses[worker_index] is None:
                    rss = _rss_bytes(process.pid)
                    observed_peak[worker_index] = max(observed_peak[worker_index], rss)
                    if rss > RSS_LIMIT_BYTES:
                        raise MemoryError(f"TRAIN_FIT worker {worker_index} exceeded 2 GiB RSS")
            if time.monotonic() >= deadline:
                raise TimeoutError("TRAIN_FIT 7200-second global deadline expired")
            if all(status == 0 for status in statuses):
                break
            time.sleep(1)
    finally:
        _terminate_workers(processes)
        for log in logs:
            log.close()
    return {
        "observed_peak_rss_bytes": observed_peak,
        "exit_statuses": [p.returncode for p in processes],
    }


def _worker(
    output: Path,
    *,
    clearance_dir: Path,
    feasibility_readout: Path,
    manifest_sha256: str,
    intent_sha256: str,
    worker_index: int,
    deadline: float,
) -> None:
    _check_clearance(clearance_dir)
    _check_feasibility_gate(feasibility_readout)
    commit, tree, files = checkout_identity()
    manifest = read_verified_json(output / "MANIFEST.json", manifest_sha256)
    _require_fit_manifest(manifest, commit=commit, tree=tree, files=files)
    intent = read_verified_json(output / "run" / "RUN-INTENT.json", intent_sha256)
    if (
        intent.get("manifest_sha256") != manifest_sha256
        or intent.get("source_commit") != commit
        or intent.get("source_tree") != tree
        or intent.get("worker_count") != WORKER_COUNT
        or intent.get("deadline_seconds") != DEADLINE_SECONDS
        or intent.get("deadline_monotonic") != deadline
        or intent.get("rss_limit_bytes_per_worker") != RSS_LIMIT_BYTES
        or intent.get("feasibility_readout_sha256") != FEASIBILITY_READOUT_SHA256
    ):
        raise ValueError("TRAIN_FIT worker intent differs from frozen source")
    cases = verify_frozen_cases(
        output,
        expected_manifest_sha256=manifest_sha256,
        source_commit=commit,
        source_tree=tree,
        source_files=files,
        clearance_sha256=CLEARANCE_SHA256,
        archive_manifest_sha256=ARCHIVE_MANIFEST_SHA256,
    )
    partition = _partition_cases(cases, worker_index)
    if len(partition) != 80:
        raise ValueError("TRAIN_FIT worker lacks eighty scheduled seat roots")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("TRAIN_FIT deadline expired before worker continuation")
    result = run_verified_cases(
        output / "run" / "workers" / str(worker_index),
        cases=partition,
        role=ROLE,
        manifest_sha256=manifest_sha256,
        deadline_seconds=remaining,
    )
    peak = _peak_rss_bytes()
    write_exclusive_json(
        output / "run" / "workers" / f"{worker_index}-PEAK-RSS.json",
        {
            "format": "second-settlement-fit-worker-rss/1",
            "worker_index": worker_index,
            "manifest_sha256": manifest_sha256,
            "peak_rss_bytes": peak,
            "rss_limit_bytes": RSS_LIMIT_BYTES,
        },
    )
    if peak > RSS_LIMIT_BYTES:
        raise MemoryError(f"TRAIN_FIT worker {worker_index} exceeded 2 GiB peak RSS")
    print(
        json.dumps(
            {
                "worker_index": worker_index,
                "completed_games": result["completed_games"],
                "peak_rss_bytes": peak,
            },
            sort_keys=True,
        ),
        flush=True,
    )


def freeze(output: Path, clearance_dir: Path, feasibility_readout: Path) -> str:
    _check_clearance(clearance_dir)
    _check_feasibility_gate(feasibility_readout)
    commit, tree, files = checkout_identity()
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
    _require_fit_manifest(manifest, commit=commit, tree=tree, files=files)
    return sha


def run(output: Path, clearance_dir: Path, feasibility_readout: Path, manifest_sha256: str) -> dict:
    """Launch exactly two board-partitioned workers and seal one complete role."""
    started = time.monotonic()
    deadline = started + DEADLINE_SECONDS
    _check_clearance(clearance_dir)
    _check_feasibility_gate(feasibility_readout)
    commit, tree, files = checkout_identity()
    manifest = read_verified_json(output / "MANIFEST.json", manifest_sha256)
    _require_fit_manifest(manifest, commit=commit, tree=tree, files=files)
    cases = verify_frozen_cases(
        output,
        expected_manifest_sha256=manifest_sha256,
        source_commit=commit,
        source_tree=tree,
        source_files=files,
        clearance_sha256=CLEARANCE_SHA256,
        archive_manifest_sha256=ARCHIVE_MANIFEST_SHA256,
    )
    if len(cases) != len(SCHEDULE) or len(_expected_game_paths(cases)) != PLANNED_GAMES:
        raise ValueError("TRAIN_FIT role omitted or duplicated a scheduled root")
    if checkout_identity() != (commit, tree, files):
        raise ValueError("TRAIN_FIT source changed before first continuation")
    if time.monotonic() >= deadline:
        raise TimeoutError("TRAIN_FIT global deadline expired during packet verification")
    run_dir = output / "run"
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "games").mkdir()
    (run_dir / "workers").mkdir()
    intent_sha = write_exclusive_json(
        run_dir / "RUN-INTENT.json",
        {
            "format": "second-settlement-fit-run-intent/1",
            "role": ROLE,
            "manifest_sha256": manifest_sha256,
            "source_commit": commit,
            "source_tree": tree,
            "deadline_seconds": DEADLINE_SECONDS,
            "deadline_monotonic": deadline,
            "worker_count": WORKER_COUNT,
            "rss_limit_bytes_per_worker": RSS_LIMIT_BYTES,
            "planned_games": PLANNED_GAMES,
            "feasibility_readout_sha256": FEASIBILITY_READOUT_SHA256,
        },
    )
    try:
        worker_evidence = _run_workers(
            output,
            clearance_dir=clearance_dir,
            feasibility_readout=feasibility_readout,
            manifest_sha256=manifest_sha256,
            intent_sha256=intent_sha,
            deadline=deadline,
        )
        result = _merge_worker_runs(
            run_dir,
            manifest_sha256=manifest_sha256,
            expected_paths=_expected_game_paths(cases),
        )
        result["elapsed_seconds"] = time.monotonic() - started
        result["worker_evidence"] = worker_evidence
        if (
            result["completed_games"] != PLANNED_GAMES
            or result["elapsed_seconds"] > DEADLINE_SECONDS
        ):
            raise ValueError("TRAIN_FIT did not complete its frozen 6400 games within 7200 seconds")
        write_exclusive_json(run_dir / "RESULT.json", result)
        return result
    except BaseException as exc:
        write_exclusive_json(
            run_dir / "FAILED.json",
            {
                "format": "second-settlement-fit-run-failure/1",
                "role": ROLE,
                "manifest_sha256": manifest_sha256,
                "source_commit": commit,
                "planned_games": PLANNED_GAMES,
                "written_worker_game_files": sum(
                    1 for _ in (run_dir / "workers").glob("*/games/*.json")
                ),
                "elapsed_seconds": time.monotonic() - started,
                "exception_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run", "worker"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clearance-dir", type=Path, required=True)
    parser.add_argument("--feasibility-readout", type=Path, required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--intent-sha256")
    parser.add_argument("--worker-index", type=int)
    parser.add_argument("--deadline-monotonic", type=float)
    args = parser.parse_args(argv)
    output = _ignored_output(args.output)
    if args.mode == "freeze":
        if args.manifest_sha256 is not None:
            parser.error("freeze does not accept a prior manifest digest")
        sha = freeze(output, args.clearance_dir, args.feasibility_readout)
        print(
            json.dumps(
                {
                    "role": ROLE,
                    "mode": "freeze",
                    "manifest_sha256": sha,
                    "planned_games": PLANNED_GAMES,
                },
                sort_keys=True,
            )
        )
        return 0
    if args.manifest_sha256 is None:
        parser.error("run/worker requires --manifest-sha256")
    if args.mode == "worker":
        if (
            args.intent_sha256 is None
            or args.worker_index is None
            or args.deadline_monotonic is None
        ):
            parser.error("worker requires parent intent, worker index and deadline")
        _worker(
            output,
            clearance_dir=args.clearance_dir,
            feasibility_readout=args.feasibility_readout,
            manifest_sha256=args.manifest_sha256,
            intent_sha256=args.intent_sha256,
            worker_index=args.worker_index,
            deadline=args.deadline_monotonic,
        )
        return 0
    result = run(output, args.clearance_dir, args.feasibility_readout, args.manifest_sha256)
    print(
        json.dumps(
            {
                "role": ROLE,
                "mode": "run",
                "completed_games": result["completed_games"],
                "elapsed_seconds": result["elapsed_seconds"],
                "observed_peak_rss_bytes": result["worker_evidence"]["observed_peak_rss_bytes"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
