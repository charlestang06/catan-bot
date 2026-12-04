"""Qualification integrity checks on synthetic filesystem records. No full games."""

import hashlib
import importlib
import json
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    directory = Path(__file__).resolve().parents[1] / "docs/experiments/v10-strength"
    monkeypatch.syspath_prepend(str(directory))
    return tuple(
        importlib.import_module(name) for name in ("freeze", "qualify", "buyer_replication")
    )


def test_json_receipt_keeps_frozen_gate_booleans(study):
    export = importlib.import_module("qualification_receipt")
    original = {"qualified": False, "checks": {"interval": np.bool_(True), "sign_flip": False}}
    assert json.loads(json.dumps(export.receipt(original))) == {
        "qualified": False,
        "checks": {"interval": True, "sign_flip": False},
    }


def test_reference_checks_actual_package_tag_runtime_and_lock(study, monkeypatch, tmp_path):
    freeze, _, _ = study
    (tmp_path / "uv.lock").write_bytes(b"pinned lock")
    lock = hashlib.sha256(b"pinned lock").hexdigest()
    tag = {
        "commit": "pinned-commit",
        "policy_identity": "explicit-v9",
        "selector": "v9-discard-value",
        "runtime": {"source": "tag-package", "engine": "pinned-engine"},
        "package_asset_sha256": {},
        "uv_lock_sha256": lock,
    }
    audit = {
        "tag": freeze.TAG,
        "reference_commit": tag["commit"],
        "focal_identity": tag["policy_identity"],
        "reference_source": "tag-package",
        "verified_sha256": {"uv.lock": lock},
        "candidate_commit": "audited",
        "candidate_source": "release-package",
    }
    runtime = {"source": "release-package", "engine": "pinned-engine"}
    monkeypatch.setattr(freeze, "pinned_reference", lambda repo: tag)
    monkeypatch.setattr(freeze, "dynamic_v9_identity", lambda name: "explicit-v9")
    monkeypatch.setattr(freeze, "package_source", lambda repo, rev: "release-package")
    assert freeze.check_reference(tmp_path, runtime, audit) == tag
    for altered in (
        {"candidate_source": "stale"},
        {"reference_commit": "wrong-tag"},
        {"verified_sha256": {}},
        {"focal_identity": "wrong-focal"},
    ):
        with pytest.raises(ValueError):
            freeze.check_reference(tmp_path, runtime, {**audit, **altered})
    with pytest.raises(ValueError):
        freeze.check_reference(tmp_path, {**runtime, "engine": "other"}, audit)
    monkeypatch.setattr(
        freeze, "package_source", lambda repo, rev: "dirty" if rev == "HEAD" else "release-package"
    )
    with pytest.raises(ValueError, match="committed checkout"):
        freeze.check_reference(tmp_path, runtime, audit)
    (tmp_path / "uv.lock").write_bytes(b"changed")
    monkeypatch.setattr(freeze, "package_source", lambda repo, rev: "release-package")
    with pytest.raises(ValueError, match="lock"):
        freeze.check_reference(tmp_path, runtime, audit)


def test_recognizes_prior_input_specs_and_wrapped_runner_manifests(study, tmp_path):
    freeze, _, _ = study
    (tmp_path / "strong.json").write_text(json.dumps({"boards": [100, 101]}))
    (tmp_path / "manifest.json").write_text(
        json.dumps({"payload": {"spec": {"boards": [101, 203]}}})
    )
    (tmp_path / "results.json").write_text(json.dumps({"payload": {"artifacts": {}}}))
    assert freeze.used_boards([tmp_path]) == {100, 101, 203}


def test_qualifier_rejects_changed_analysis_and_different_actual_board_draw(
    study, monkeypatch, tmp_path
):
    _, qualify, _ = study
    monkeypatch.setattr(qualify, "HERE", tmp_path)
    monkeypatch.setattr(qualify, "analysis_hashes", lambda: {"qualify.py": "current"})
    target = tmp_path / "locked-freeze.json"
    monkeypatch.setattr(
        qualify, "committed_freeze", lambda *args: (json.loads(target.read_bytes()), "abc")
    )
    packet = {
        "analysis_sha256": {"qualify.py": "old"},
        "board_generator_seed": 42,
        "prior_assigned_boards": [],
    }
    target.write_text(json.dumps(packet))
    with pytest.raises(ValueError, match="analysis"):
        qualify.qualify("locked", tmp_path, tmp_path)
    target.write_text(json.dumps({**packet, "analysis_sha256": qualify.analysis_hashes()}))
    manifests = {field: {"spec": {"boards": [i]}} for i, field in enumerate(qualify.FIELDS)}
    monkeypatch.setattr(qualify, "collect", lambda *args: ({}, manifests, {}))
    with pytest.raises(ValueError, match="generated independent assignment"):
        qualify.qualify("locked", tmp_path, tmp_path)


def test_replication_rejects_wrong_implementation_and_discovery_reuse(study, monkeypatch, tmp_path):
    _, _, buyer = study
    tag = {
        "runtime": {"source": "tag", "engine": "pinned"},
        "selector": "v9-discard-value",
        "max_game_steps": 4000,
        "opponent_lineups": dict.fromkeys(buyer.FIELDS, ["v9-discard-value"] * 3),
    }
    source = "predeclared-package"
    monkeypatch.setattr(buyer, "pinned_reference", lambda repo: tag)
    monkeypatch.setattr(buyer, "package_source", lambda repo, revision: source)
    monkeypatch.setattr(
        buyer, "PANELS", {"run": ("candidate", "v10-fast-market", "frozen-revision")}
    )
    discovery = json.loads((buyer.HERE / "inputs" / "screen3" / "strong.json").read_text())[
        "boards"
    ][0]
    for wrong_source, board in (("stale-package", 44), (source, discovery)):
        manifest = {
            "identity": {"engine": "pinned", "source": wrong_source},
            "spec": {
                "reference": "reference",
                "arms": {"reference": "v9-discard-value", "candidate": "v10-fast-market"},
                "role": "development",
                "boards": [board],
                "max_game_steps": 4000,
                "opponent_lineup": ["v9-discard-value"] * 3,
            },
        }
        monkeypatch.setattr(
            buyer,
            "collect",
            lambda *args, data=manifest: ({}, dict.fromkeys(buyer.FIELDS, data), {}),
        )
        with pytest.raises(ValueError, match="source, benchmark or overlapping"):
            buyer.summarize(tmp_path, tmp_path)


def test_predeclared_gate_cannot_be_changed_after_committing(study, monkeypatch, tmp_path):
    _, qualify, _ = study
    here = tmp_path / "docs/experiments/v10-strength"
    here.mkdir(parents=True)
    stage = "independent"
    inputs = here / "inputs" / stage
    inputs.mkdir(parents=True)
    frozen = here / f"{stage}-freeze.json"
    frozen.write_bytes(b'{"threshold":5}')
    for field in qualify.FIELDS:
        (inputs / f"{field}.json").write_bytes(b'{"boards":[100,101]}')
    monkeypatch.setattr(qualify, "HERE", here)

    def run(*args):
        return qualify.git(tmp_path, *args)

    run("init", "--quiet")
    run("add", "docs")
    run("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "Predeclare")
    spec, commit = qualify.committed_freeze(stage)
    assert spec["threshold"] == 5
    frozen.write_bytes(b'{"threshold":1}')
    with pytest.raises(ValueError, match="committed predeclaration"):
        qualify.committed_freeze(stage)
    frozen.write_bytes(b'{"threshold":5}')
    (inputs / "strong.json").write_bytes(b'{"boards":[101,100]}')
    with pytest.raises(ValueError, match="input differs"):
        qualify.committed_freeze(stage, commit)
