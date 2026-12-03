from dataclasses import replace

import numpy as np

from colonist_rl.opening_position_value import (
    FEATURE_NAMES,
    expected_recipe_access,
    fit_opening_estimator,
    opening_slate,
)
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game


def test_setup_slate_keeps_incumbent_and_returns_exact_public_menu_objects():
    view = corrected_game().reset(seed=17)
    raw = PublicTurnPlannerPolicy().act(view)
    slate = opening_slate(view, raw)
    assert len(slate) == 4
    assert slate[0].action is raw
    assert len({c.action for c in slate}) == 4
    assert all(any(c.action is a for a in view.legal_actions) for c in slate)
    assert all(len(c.features) == len(FEATURE_NAMES) for c in slate)
    assert opening_slate(replace(view, bank=(0,) * 5, beliefs=()), raw) == slate

    expanded = opening_slate(view, raw, include_remaining=True)
    assert expanded[:4] == slate
    assert len(expanded) == len(view.legal_actions)
    assert {id(c.action) for c in expanded} == {id(a) for a in view.legal_actions}
    remaining = [c.recipe_score for c in expanded[4:]]
    assert remaining == sorted(remaining, reverse=True)

    recipe_slate = opening_slate(view, raw, start_from_recipe=True)
    all_from_recipe = opening_slate(view, raw, start_from_recipe=True, include_remaining=True)
    assert recipe_slate[0].action is max(slate, key=lambda c: c.recipe_score).action
    assert all_from_recipe[:4] == recipe_slate
    assert {id(c.action) for c in all_from_recipe} == {id(a) for a in view.legal_actions}


def test_roll_samples_preserve_joint_recipe_income():
    # With one roll, one shared number can pay for a whole road.
    casts = np.array([[6], [8]])
    correlated = np.zeros((13, 5), dtype=int)
    independent = correlated.copy()
    correlated[6, :2] = (1, 1)
    independent[6, 0] = independent[8, 1] = 1
    empty = np.zeros(5, dtype=int)
    assert expected_recipe_access(correlated, empty, casts)[0] == 0.5
    assert expected_recipe_access(independent, empty, casts)[0] == 0


def test_estimator_learns_from_relative_outcomes_with_separate_stages():
    features = np.zeros((2, len(FEATURE_NAMES)))
    features[1, 0] = 1
    fit = fit_opening_estimator(
        [(1, features, np.array([0.2, 1.25])), (2, features, np.array([1.25, 0.2]))]
    )
    assert fit.value(1, features[1]) > fit.value(1, features[0])
    assert fit.value(2, features[1]) < fit.value(2, features[0])
