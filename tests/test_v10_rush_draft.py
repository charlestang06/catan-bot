import json
from pathlib import Path

import numpy as np

from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.v10_rush_draft import (
    _COEFFICIENTS,
    FEATURES,
    _pay_city,
    _scores,
    choose_rush_draft,
    pair_features,
)
from colonist_rl.simulator import corrected_game


def test_exact_city_funding_honors_whole_harbor_and_reserves_recipe():
    hands = np.array([[[4, 0, 0, 2, 1], [3, 0, 0, 2, 1]], [[8, 0, 0, 2, 1], [7, 0, 0, 2, 1]]])
    ratios = np.array([[[2, 4, 4, 4, 4]], [[4, 4, 4, 4, 4]]])
    can, paid = _pay_city(hands, ratios)
    assert can.tolist() == [[True, False], [True, False]]
    np.testing.assert_array_equal(paid[:, 0], np.zeros((2, 5), dtype=int))


def test_pair_forecast_tracks_order_and_matches_frozen_fit():
    board = corrected_game().reset(740395161).board
    a, b = 0, 27
    rows = pair_features(board, [a, b], [b, a])
    static = [
        FEATURES.index(k)
        for k in ("gross_pips", "scarce_wheat_ore", "robber_exposure", "harbor_income")
    ]
    np.testing.assert_array_equal(rows[0, static], rows[1, static])
    assert not np.array_equal(rows[0], rows[1])
    assert np.all((rows[:, 2] >= 0) & (rows[:, 2] <= 1))
    assert np.all(rows[:, 3:5] <= 4)
    np.testing.assert_allclose(_scores(board)[[a, b], [b, a]], rows @ _COEFFICIENTS)
    study = Path(__file__).resolve().parents[1] / "docs/experiments/v10-rush-draft/fit.json"
    report = json.loads(study.read_text())
    assert report["coefficients"] == _COEFFICIENTS.tolist()
    assert report["diagnostics"]["development"]["fitted"]["boards"] == 70


def test_picks_on_both_draft_rounds_are_original_actions_and_roads_pass_through():
    game = corrected_game()
    view = game.reset(740395162)
    for _ in range(16):
        incumbent = view.legal_actions[0]
        decision = choose_rush_draft(view, incumbent)
        if setup_stage(view):
            assert any(choice is decision for choice in view.legal_actions)
        else:
            assert decision is incumbent
        view = game.step(decision).observation
