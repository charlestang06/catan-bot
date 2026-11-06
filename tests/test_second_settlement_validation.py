"""Public choice freeze and board-unit label-validation gates."""


def test_validation_gate_requires_win_margin_and_lower_regret_than_both_controls():
    from tools.second_settlement_readout import OpeningCaseData
    from tools.second_settlement_validation import score_frozen_validation

    cases = tuple(
        OpeningCaseData(
            board,
            seat,
            (0, 1, 2, 3, 4),
            (10, 11, 12, 13, 14),
            ((0.0,),) * 5,
            ((False,) * 8, (True,) * 8, (False,) * 8, (False,) * 8, (False,) * 8),
            ((-1.0,) * 8, (1.0,) * 8, (-1.0,) * 8, (-1.0,) * 8, (-1.0,) * 8),
        )
        for board in range(157650048, 157650064)
        for seat in range(4)
    )
    choices = tuple(
        {
            "board_seed": case.board_seed,
            "focal_seat": case.focal_seat,
            "raw_index": 0,
            "learned_index": 1,
            "h_production_index": 0,
            "retired_surrogate_index": 0,
        }
        for case in cases
    )
    report = score_frozen_validation(cases, choices)
    assert report["gate"] == "OPEN_H_PILOT"
    assert report["changed_roots"] == 64
    assert report["changed_boards"] == 16
    assert report["learned_minus_raw_net_wins"] == 512
    assert report["board_mean_win_regret"]["learned"] == 0
    assert report["board_mean_win_regret"]["h_production"] == 1
    assert report["board_mean_win_regret"]["retired_surrogate"] == 1
    tied_control = tuple(dict(choice, retired_surrogate_index=1) for choice in choices)
    assert score_frozen_validation(cases, tied_control)["gate"] == "STOP_LABEL_VALIDATION"


def test_public_choice_freeze_uses_original_menu_without_rollout_labels(tmp_path):
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, load_frozen_model
    from tools.second_settlement_counterfactual import capture_second_root, freeze_case_receipt
    from tools.second_settlement_validation import public_choices_from_receipt

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="LABEL_VALIDATION", world_count=8)
    model_file = {
        "schema": "second-settlement-outcome-linear/1",
        "columns": list(FEATURE_COLUMNS),
        "mean": [0.0] * len(FEATURE_COLUMNS),
        "scale": [1.0] * len(FEATURE_COLUMNS),
        "win_coef": [0.0] * len(FEATURE_COLUMNS),
        "margin_coef": [0.0] * len(FEATURE_COLUMNS),
        "train_data_sha256": "d" * 64,
        "fit_seed": 20261106,
        "regularization": 10,
    }
    from tools.second_settlement_counterfactual import write_exclusive_json

    path = tmp_path / "model.json"
    sha = write_exclusive_json(path, model_file)
    model = load_frozen_model(path, expected_sha256=sha)
    choice = public_choices_from_receipt(receipt, model=model)
    assert choice["raw_index"] == root.raw_index
    assert choice["learned_index"] == root.raw_index
    assert choice["h_production_index"] in root.candidate_indices
    assert choice["retired_surrogate_index"] in root.candidate_indices
    assert choice["candidate_indices"] == list(root.candidate_indices)


def test_public_choice_packet_seals_before_any_outcome_and_refuses_rerun(tmp_path):
    import json

    import pytest

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, load_frozen_model
    from tools.second_settlement_counterfactual import write_exclusive_json
    from tools.second_settlement_role import freeze_cases
    from tools.second_settlement_validation import freeze_public_choices

    packet = tmp_path / "packet"
    manifest_sha = freeze_cases(
        packet,
        schedule=((7, 3),),
        role="LABEL_VALIDATION",
        world_count=8,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    width = len(FEATURE_COLUMNS)
    model_file = {
        "schema": "second-settlement-outcome-linear/1",
        "columns": list(FEATURE_COLUMNS),
        "mean": [0.0] * width,
        "scale": [1.0] * width,
        "win_coef": [0.0] * width,
        "margin_coef": [0.0] * width,
        "train_data_sha256": "d" * 64,
        "fit_seed": 20261106,
        "regularization": 10,
    }
    model_path = tmp_path / "model.json"
    model_sha = write_exclusive_json(model_path, model_file)
    model = load_frozen_model(model_path, expected_sha256=model_sha)
    choices_path = packet / "CHOICES.json"
    choices_sha = freeze_public_choices(
        packet,
        manifest_sha256=manifest_sha,
        model=model,
        model_sha256=model_sha,
        schedule=((7, 3),),
        output=choices_path,
    )
    choices = json.loads(choices_path.read_text())
    assert choices_sha and len(choices["choices"]) == 1
    assert choices["model_sha256"] == model_sha
    with pytest.raises(FileExistsError):
        freeze_public_choices(
            packet,
            manifest_sha256=manifest_sha,
            model=model,
            model_sha256=model_sha,
            schedule=((7, 3),),
            output=choices_path,
        )
    (packet / "run").mkdir()
    with pytest.raises(ValueError, match="before.*outcome"):
        freeze_public_choices(
            packet,
            manifest_sha256=manifest_sha,
            model=model,
            model_sha256=model_sha,
            schedule=((7, 3),),
            output=packet / "LATE-CHOICES.json",
        )


def test_validation_cli_requires_exact_fit_receipt_and_model_hash(tmp_path):
    import pytest

    from tools.second_settlement_counterfactual import write_exclusive_json
    from tools.validate_second_settlement_model import verify_fit_receipt

    model_sha = "a" * 64
    fit = {
        "format": "second-settlement-train-fit/1",
        "board_count": 40,
        "case_count": 160,
        "matched_games": 6400,
        "model_sha256": model_sha,
        "selected_regularization": 10,
        "train_data_sha256": "b" * 64,
    }
    path = tmp_path / "FIT-READOUT.json"
    digest = write_exclusive_json(path, fit)
    verify_fit_receipt(
        path,
        expected_sha256=digest,
        model_sha256=model_sha,
        model_data_sha256="b" * 64,
        model_regularization=10,
    )
    with pytest.raises(ValueError, match="FIT|model"):
        verify_fit_receipt(
            path,
            expected_sha256=digest,
            model_sha256="c" * 64,
            model_data_sha256="b" * 64,
            model_regularization=10,
        )
