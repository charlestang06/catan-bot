"""Pre-outcome gates for the fresh second-settlement label-validation role."""


def _zero_model(tmp_path):
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS
    from tools.second_settlement_counterfactual import write_exclusive_json

    width = len(FEATURE_COLUMNS)
    model = {
        "schema": "second-settlement-outcome-linear/1",
        "columns": list(FEATURE_COLUMNS),
        "mean": [0.0] * width,
        "scale": [1.0] * width,
        "win_coef": [0.0] * width,
        "margin_coef": [0.0] * width,
        "train_data_sha256": "b" * 64,
        "fit_seed": 20261106,
        "regularization": 10,
    }
    path = tmp_path / "model.json"
    return path, write_exclusive_json(path, model)


def test_fit_gate_requires_exact_fresh_train_packet_and_model(tmp_path):
    import hashlib

    import pytest

    from tools import run_second_settlement_validation as runner
    from tools.second_settlement_counterfactual import write_exclusive_json

    model_path, model_sha = _zero_model(tmp_path)
    report = {
        "format": "second-settlement-train-fit/1",
        "board_count": 40,
        "case_count": 160,
        "matched_games": 6400,
        "model_sha256": model_sha,
        "train_data_sha256": "b" * 64,
        "selected_regularization": 10,
        "train_manifest_sha256": runner.TRAIN_MANIFEST_SHA256,
        "train_result_sha256": "e" * 64,
        "fit_source_commit": "a" * 40,
        "fit_source_tree": "c" * 40,
        "fit_module_sha256": hashlib.sha256(
            (runner.ROOT / "tools/fit_second_settlement_model.py").read_bytes()
        ).hexdigest(),
    }
    fit_path = tmp_path / "FIT-READOUT.json"
    fit_sha = write_exclusive_json(fit_path, report)
    runner.verify_fit_gate(model_path, model_sha, fit_path, fit_sha)
    with pytest.raises(ValueError, match="TRAIN_FIT|fresh"):
        runner.verify_fit_gate(model_path, model_sha, fit_path, "f" * 64)
    with pytest.raises(ValueError, match="model"):
        runner.verify_fit_gate(model_path, "f" * 64, fit_path, fit_sha)
    report["train_manifest_sha256"] = "f" * 64
    fit_path.write_text(__import__("json").dumps(report))
    tampered_sha = hashlib.sha256(fit_path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="TRAIN_FIT|fresh"):
        runner.verify_fit_gate(model_path, model_sha, fit_path, tampered_sha)


def test_choices_gate_checks_exact_public_cases_and_original_indices(tmp_path):
    import hashlib
    import json

    import pytest

    from colonist_rl.second_settlement_outcome import load_frozen_model
    from tools import run_second_settlement_validation as runner
    from tools.second_settlement_counterfactual import read_verified_json
    from tools.second_settlement_role import freeze_cases, verify_frozen_cases
    from tools.second_settlement_validation import freeze_public_choices

    packet = tmp_path / "packet"
    schedule = ((7, 3),)
    manifest_sha = freeze_cases(
        packet,
        schedule=schedule,
        role="LABEL_VALIDATION",
        world_count=8,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    manifest = read_verified_json(packet / "MANIFEST.json", manifest_sha)
    cases = verify_frozen_cases(
        packet,
        expected_manifest_sha256=manifest_sha,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    model_path, model_sha = _zero_model(tmp_path)
    choice_sha = freeze_public_choices(
        packet,
        manifest_sha256=manifest_sha,
        model=load_frozen_model(model_path, expected_sha256=model_sha),
        model_sha256=model_sha,
        schedule=schedule,
        output=packet / "CHOICES.json",
        source_commit="d" * 40,
        source_tree="e" * 40,
    )
    runner.verify_choices(packet, manifest_sha, model_sha, choice_sha, manifest, cases, schedule)
    with pytest.raises(ValueError, match="choices"):
        runner.verify_choices(packet, manifest_sha, model_sha, "f" * 64, manifest, cases, schedule)
    choices = json.loads((packet / "CHOICES.json").read_text())
    choices["choices"][0]["learned_index"] = 99999
    (packet / "CHOICES.json").write_text(json.dumps(choices))
    bad_sha = hashlib.sha256((packet / "CHOICES.json").read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="choices"):
        runner.verify_choices(packet, manifest_sha, model_sha, bad_sha, manifest, cases, schedule)


def test_fresh_role_freeze_choice_then_run_writes_choice_bound_intent(tmp_path, monkeypatch):
    import hashlib
    import json

    from colonist_rl.second_settlement_outcome import load_frozen_model
    from tools import run_second_settlement_validation as runner
    from tools import second_settlement_role as role
    from tools.second_settlement_counterfactual import OpeningOutcome
    from tools.second_settlement_validation import freeze_public_choices

    schedule = ((7, 3),)
    packet = tmp_path / "packet"
    model_path, model_sha = _zero_model(tmp_path)
    monkeypatch.setattr(runner, "SCHEDULE", schedule)
    monkeypatch.setattr(runner, "PLANNED_GAMES", 40)
    monkeypatch.setattr(runner, "_ignored_output", lambda path: path)
    monkeypatch.setattr(runner, "_check_clearance", lambda *_a: None)
    monkeypatch.setattr(runner, "checkout_identity", lambda: ("a" * 40, "b" * 40, {}))
    monkeypatch.setattr(runner, "verify_fit_gate", lambda *_a: {})
    base = [
        "--output",
        str(packet),
        "--clearance-dir",
        str(tmp_path),
        "--model",
        str(model_path),
        "--model-sha256",
        model_sha,
        "--fit-readout",
        str(tmp_path / "fit.json"),
        "--fit-readout-sha256",
        "f" * 64,
    ]
    assert runner.main(["freeze", *base]) == 0
    manifest_sha = hashlib.sha256((packet / "MANIFEST.json").read_bytes()).hexdigest()
    choice_sha = freeze_public_choices(
        packet,
        manifest_sha256=manifest_sha,
        model=load_frozen_model(model_path, expected_sha256=model_sha),
        model_sha256=model_sha,
        schedule=schedule,
        output=packet / "CHOICES.json",
        source_commit="c" * 40,
        source_tree="d" * 40,
    )
    monkeypatch.setattr(role, "sample_root_world", lambda *_a, **kw: kw["slot"])
    monkeypatch.setattr(
        role,
        "run_candidate_world",
        lambda _root, slot, index, *, deadline: OpeningOutcome(
            slot, index, True, 10, 8, 3, 123, True
        ),
    )
    assert (
        runner.main(
            ["run", *base, "--manifest-sha256", manifest_sha, "--choices-sha256", choice_sha]
        )
        == 0
    )
    intent = json.loads((packet / "run" / "RUN-INTENT.json").read_text())
    assert intent["choices_sha256"] == choice_sha
    assert json.loads((packet / "run" / "RESULT.json").read_text())["completed_games"] == 40
