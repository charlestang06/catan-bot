import numpy as np

from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.v10_strength_open import _invest, choose_strength_open
from colonist_rl.simulator import corrected_game


def test_a_maritime_investment_spends_surplus_and_starts_production():
    hand = np.array([[2, 0, 0, 2, 2], [2, 0, 0, 2, 2]], dtype=float)
    income = np.zeros_like(hand)
    ratios = np.array([[2, 4, 4, 4, 4], [4, 4, 4, 4, 4]])
    cost = np.array([0, 0, 0, 2, 3])
    upgrade = np.ones_like(hand)
    after, production, remaining, bought = _invest(
        hand, income, ratios, cost, np.array([10.0, 10.0]), np.array([True, True]), upgrade
    )
    np.testing.assert_array_equal(bought, [True, False])
    np.testing.assert_array_equal(after[0], np.zeros(5))
    np.testing.assert_array_equal(after[1], hand[1])
    np.testing.assert_array_equal(production[0], upgrade[0])
    np.testing.assert_array_equal(production[1], income[1])
    np.testing.assert_array_equal(remaining, [10, 10])


def test_public_draft_actions_are_legal_on_both_rounds_and_roads_pass_through():
    game = corrected_game()
    view = game.reset(51302741)
    stages = set()
    for _ in range(16):
        incumbent = view.legal_actions[0]
        stage = setup_stage(view)
        if stage is None:
            assert choose_strength_open(view, incumbent) is incumbent
            action = incumbent
        else:
            stages.add(stage)
            action = choose_strength_open(view, incumbent)
            assert any(action is a for a in view.legal_actions)
            assert choose_strength_open(view, incumbent, "recipe") in view.legal_actions
        view = game.step(action).observation
    assert stages == {1, 2}
