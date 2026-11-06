"""A two-worker fit role must keep board partitions and journals exact."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class _Root:
    board_seed: int


def _journal(worker_dir, name: str):
    games = worker_dir / "games"
    games.mkdir(parents=True)
    payload = (json.dumps({"case": name}) + "\n").encode()
    target = games / name
    target.write_bytes(payload)
    return {"path": f"games/{name}", "sha256": hashlib.sha256(payload).hexdigest()}


def _result(worker_dir, refs, manifest_sha):
    body = {
        "format": "second-settlement-run-result/1",
        "role": "TRAIN_FIT",
        "manifest_sha256": manifest_sha,
        "planned_games": len(refs),
        "completed_games": len(refs),
        "elapsed_seconds": 2.0,
        "games": refs,
    }
    (worker_dir / "RESULT.json").write_text(json.dumps(body))
    (worker_dir.parent / f"{worker_dir.name}-PEAK-RSS.json").write_text(
        json.dumps(
            {
                "format": "second-settlement-fit-worker-rss/1",
                "worker_index": int(worker_dir.name),
                "manifest_sha256": manifest_sha,
                "peak_rss_bytes": 100_000_000,
                "rss_limit_bytes": 2 * 1024**3,
            }
        )
    )


def test_fit_partition_assigns_whole_boards_to_exactly_one_worker():
    from tools.run_second_settlement_fit import SCHEDULE, _partition_cases

    cases = [(_Root(board), {}) for board, _ in SCHEDULE]
    first = _partition_cases(cases, 0)
    second = _partition_cases(cases, 1)
    assert len(first) == len(second) == 80
    assert not {root.board_seed for root, _ in first} & {root.board_seed for root, _ in second}
    assert {root.board_seed for root, _ in first + second} == set(range(157650008, 157650048))


def test_fit_merger_verifies_every_worker_game_and_flattens_for_shared_readout(tmp_path):
    from tools.run_second_settlement_fit import _merge_worker_runs

    manifest_sha = "a" * 64
    run = tmp_path / "run"
    (run / "games").mkdir(parents=True)
    workers = run / "workers"
    workers.mkdir()
    names = ("157650008-0-0-1.json", "157650009-0-0-1.json")
    for worker_id, name in enumerate(names):
        worker = workers / str(worker_id)
        worker.mkdir()
        ref = _journal(worker, name)
        _result(worker, [ref], manifest_sha)
    merged = _merge_worker_runs(
        run,
        manifest_sha256=manifest_sha,
        expected_paths={f"games/{name}" for name in names},
    )
    assert merged["completed_games"] == 2
    assert {ref["path"] for ref in merged["games"]} == {f"games/{name}" for name in names}
    assert all((run / "games" / name).exists() for name in names)
    assert all(worker["peak_rss_bytes"] == 100_000_000 for worker in merged["worker_results"])


def test_fit_merger_rejects_tampered_worker_journal(tmp_path):
    from tools.run_second_settlement_fit import _merge_worker_runs

    manifest_sha = "b" * 64
    run = tmp_path / "run"
    (run / "games").mkdir(parents=True)
    worker = run / "workers" / "0"
    worker.mkdir(parents=True)
    ref = _journal(worker, "157650008-0-0-1.json")
    _result(worker, [ref], manifest_sha)
    (worker / ref["path"]).write_text("tampered\n")
    with pytest.raises(ValueError, match="SHA-256|digest"):
        _merge_worker_runs(
            run,
            manifest_sha256=manifest_sha,
            expected_paths={ref["path"]},
            worker_count=1,
        )


def test_fit_role_requires_exact_positive_feasibility_gate(tmp_path, monkeypatch):
    from tools import run_second_settlement_fit as fit

    report = {
        "format": "second-settlement-feasibility-readout/1",
        "gate": "CONTINUE_NORMAL",
        "packet_manifest_sha256": fit.FEASIBILITY_MANIFEST_SHA256,
        "runner_result_sha256": fit.FEASIBILITY_RESULT_SHA256,
        "readout_source_commit": fit.FEASIBILITY_READOUT_COMMIT,
        "headroom": {"roots": 32, "boards": 8},
    }
    path = tmp_path / "FEASIBILITY-READOUT.json"
    path.write_text(json.dumps(report))
    monkeypatch.setattr(
        fit, "FEASIBILITY_READOUT_SHA256", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    fit._check_feasibility_gate(path)
    report["gate"] = "STOP_NO_HEADROOM"
    path.write_text(json.dumps(report))
    monkeypatch.setattr(
        fit, "FEASIBILITY_READOUT_SHA256", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    with pytest.raises(ValueError, match="feasibility|gate"):
        fit._check_feasibility_gate(path)
