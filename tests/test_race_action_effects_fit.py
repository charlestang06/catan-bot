import numpy as np

from colonist_rl.race_action_effects import BUY, TRADE
from colonist_rl.race_action_effects_fit import fit_ridge, paired_differences


def test_targets_are_differenced_within_case_against_end_across_shared_replicates():
    outcomes = [
        [
            {"own_feasible": True, "own_point": True, "rival_point": False, "rival_win": False},
            {"own_feasible": False, "own_point": False, "rival_point": True, "rival_win": True},
        ],
        [
            {"own_feasible": False, "own_point": False, "rival_point": True, "rival_win": False},
            {"own_feasible": True, "own_point": False, "rival_point": True, "rival_win": False},
        ],
    ]
    np.testing.assert_array_equal(paired_differences(outcomes), [[0.0, -0.5, 0.5, 0.5]])


def test_ridge_uses_a_separate_intercept_for_buy_and_keeps_zero_deltas():
    x = np.zeros((4, 2))
    y = np.array([[1.0, 0.5], [0, 0], [-0.5, 0.0], [-0.5, 0]])
    model = fit_ridge(x, y, (TRADE, TRADE, BUY, BUY), np.ones(4))
    np.testing.assert_allclose(model[TRADE].predict([0, 0]), [0.5, 0.25])
    np.testing.assert_allclose(model[BUY].predict([0, 0]), [-0.5, 0])
