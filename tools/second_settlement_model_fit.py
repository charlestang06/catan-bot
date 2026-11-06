"""Fit one frozen public second-settlement value model on TRAIN_FIT boards only."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, FrozenSecondSettlementValue
from tools.second_settlement_readout import (
    OpeningCaseData,
    fit_pairwise_model,
    h_production_control,
    leave_one_board_out,
)

_TRAIN_BOARDS = set(range(157650008, 157650048))
_PENALTIES = (1, 10, 100)
_FIT_SEED = 20261106


def _training_data_sha256(cases: tuple[OpeningCaseData, ...]) -> str:
    """Hash exactly the public features and sanitized terminal training labels."""
    rows = [asdict(case) for case in cases]
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fit_frozen_train_model(cases: tuple[OpeningCaseData, ...]) -> tuple[dict, dict]:
    """Select λ by leave-one-board-out wins and fit on the 40 TRAIN_FIT boards."""
    if (
        len(cases) != 160
        or {case.board_seed for case in cases} != _TRAIN_BOARDS
        or any(
            {case.focal_seat for case in cases if case.board_seed == board} != set(range(4))
            for board in _TRAIN_BOARDS
        )
        or any(
            len(case.indices) != 5
            or len(case.wins[0]) != 8
            or len(case.features[0]) != len(FEATURE_COLUMNS)
            for case in cases
        )
    ):
        raise ValueError("frozen model fit requires the exact 40-board TRAIN_FIT role")
    screens = {
        str(penalty): leave_one_board_out(cases, regularization=penalty) for penalty in _PENALTIES
    }
    selected = max(
        _PENALTIES,
        key=lambda penalty: (
            screens[str(penalty)]["board_mean_win_delta"],
            screens[str(penalty)]["board_mean_margin_delta"],
            penalty,
        ),
    )
    model = fit_pairwise_model(cases, regularization=selected)
    FrozenSecondSettlementValue(model.mean, model.scale, model.win_coef, model.margin_coef)
    data_sha = _training_data_sha256(cases)
    bundle = {
        "schema": "second-settlement-outcome-linear/1",
        "columns": list(FEATURE_COLUMNS),
        "mean": list(model.mean),
        "scale": list(model.scale),
        "win_coef": list(model.win_coef),
        "margin_coef": list(model.margin_coef),
        "train_data_sha256": data_sha,
        "fit_seed": _FIT_SEED,
        "regularization": selected,
    }
    report = {
        "format": "second-settlement-train-fit/1",
        "independent_unit": "logical_board",
        "board_count": len(_TRAIN_BOARDS),
        "case_count": len(cases),
        "matched_games": 6400,
        "train_data_sha256": data_sha,
        "penalties": list(_PENALTIES),
        "tie_order": "board_mean_win_delta,board_mean_margin_delta,higher_regularization",
        "selected_regularization": selected,
        "leave_one_board_out_by_regularization": screens,
        "selected_shuffled_label_control": leave_one_board_out(
            cases,
            regularization=selected,
            shuffled_train_labels=True,
            shuffle_seed=_FIT_SEED,
        ),
        "fixed_h_production_control": h_production_control(cases),
    }
    return bundle, report
