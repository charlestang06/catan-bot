"""Prospective TRAIN_FIT model selection and exact model-file contract."""


def test_train_fit_selects_board_unit_regularization_and_loadable_model(tmp_path):
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, load_frozen_model
    from tools.second_settlement_counterfactual import write_exclusive_json
    from tools.second_settlement_model_fit import fit_frozen_train_model
    from tools.second_settlement_readout import OpeningCaseData

    def feature(x):
        row = [0.0] * len(FEATURE_COLUMNS)
        row[0] = x
        return tuple(row)

    cases = tuple(
        OpeningCaseData(
            board,
            seat,
            (0, 1, 2, 3, 4),
            (10, 11, 12, 13, 14),
            tuple(feature(x) for x in (0, 1, -1, -2, -3)),
            ((False,) * 8, (True,) * 8, (False,) * 8, (False,) * 8, (False,) * 8),
            ((-1.0,) * 8, (1.0,) * 8, (-1.0,) * 8, (-1.0,) * 8, (-1.0,) * 8),
        )
        for board in range(157650008, 157650048)
        for seat in range(4)
    )
    model_file, report = fit_frozen_train_model(cases)
    assert model_file["schema"] == "second-settlement-outcome-linear/1"
    assert model_file["columns"] == list(FEATURE_COLUMNS)
    assert model_file["regularization"] == 100
    assert model_file["fit_seed"] == 20261106
    assert len(model_file["win_coef"]) == len(FEATURE_COLUMNS)
    assert report["board_count"] == 40
    assert report["selected_regularization"] == 100
    assert set(report["leave_one_board_out_by_regularization"]) == {"1", "10", "100"}
    path = tmp_path / "model.json"
    digest = write_exclusive_json(path, model_file)
    fitted = load_frozen_model(path, expected_sha256=digest)
    assert fitted.score(cases[0].features[1])[0] > fitted.score(cases[0].features[0])[0]


def test_offline_choice_matches_exact_public_actor_on_original_menu():
    from colonist_rl.second_settlement_outcome import (
        FEATURE_COLUMNS,
        FrozenSecondSettlementValue,
        SecondSettlementOutcomePolicy,
        public_features,
    )
    from tools.second_settlement_counterfactual import capture_second_root
    from tools.second_settlement_readout import OpeningCaseData, PairwiseModel, _chosen

    root = capture_second_root(7, 3)
    features = tuple(
        public_features(root.view, root.view.legal_actions[index])
        for index in root.candidate_indices
    )
    column = next(
        column
        for column in range(len(FEATURE_COLUMNS))
        if max(row[column] for row in features[1:]) > features[0][column]
    )
    weights = [0.0] * len(FEATURE_COLUMNS)
    weights[column] = 100.0
    zeros = (0.0,) * len(FEATURE_COLUMNS)
    ones = (1.0,) * len(FEATURE_COLUMNS)
    pairwise = PairwiseModel(zeros, ones, tuple(weights), zeros)
    case = OpeningCaseData(
        7,
        3,
        root.candidate_indices,
        tuple(root.view.legal_actions[index].target for index in root.candidate_indices),
        features,
        ((False,) * 4,) * 5,
        ((0.0,) * 4,) * 5,
    )
    offline = root.candidate_indices[_chosen(case, pairwise)]
    actor = SecondSettlementOutcomePolicy(
        FrozenSecondSettlementValue(zeros, ones, tuple(weights), zeros)
    )
    assert actor.plan(root.view).root_index == offline


def test_fit_command_writes_one_source_bound_model_and_report(tmp_path, monkeypatch):
    import json

    import pytest

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS
    from tools import fit_second_settlement_model as command

    width = len(FEATURE_COLUMNS)
    model = {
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
    monkeypatch.setattr(command, "ROOT", tmp_path)
    monkeypatch.setattr(command, "_git", lambda *args: "" if args[0] == "status" else "a" * 40)
    monkeypatch.setattr(command, "load_verified_packet", lambda *_a, **_k: ("case",))
    monkeypatch.setattr(
        command,
        "fit_frozen_train_model",
        lambda _cases: (model, {"selected_regularization": 10, "board_count": 40}),
    )
    (tmp_path / "runs").mkdir()
    output = tmp_path / "runs" / "fitted"
    args = (
        "--packet",
        str(tmp_path / "packet"),
        "--manifest-sha256",
        "b" * 64,
        "--result-sha256",
        "c" * 64,
        "--output",
        str(output),
    )
    assert command.main(list(args)) == 0
    assert json.loads((output / "model.json").read_text()) == model
    report = json.loads((output / "FIT-READOUT.json").read_text())
    assert report["selected_regularization"] == 10
    assert report["model_sha256"]
    assert report["fit_source_commit"] == "a" * 40
    with pytest.raises(FileExistsError):
        command.main(list(args))
