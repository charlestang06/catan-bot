"""Test second-settlement learning and the frozen exact-menu chooser."""

import json

import pytest

from colonist_rl.joint_strategy import first_placement
from colonist_rl.opening_position_value import opening_slate, setup_stage
from colonist_rl.second_placement import (
    FEATURES,
    SecondPlacementModel,
    candidate_features,
    fit_second_placement,
)
from tools.joint_strategy_match import new_match, play_setup


def _features(value):
    return (value,) + (0.0,) * (len(FEATURES) - 1)


def test_centering_removes_the_shared_menu_outcome_level():
    choices = [_features(-1), _features(1)]
    base = [(False, choices, (0.0, 1.0)), (True, choices, (0.4, 0.1))]
    shifted = [(False, choices, (0.5, 1.5)), (True, choices, (0.2, -0.1))]
    assert fit_second_placement(base).coefficients == pytest.approx(
        fit_second_placement(shifted).coefficients
    )


def test_fit_prioritizes_menus_reached_after_changed_first_picks():
    choices = [_features(-1), _features(1)]
    groups = [(False, choices, (1.0, 0.0)), (True, choices, (0.0, 1.0))]
    model = fit_second_placement(groups)
    assert model.best_index(choices) == 1


def test_frozen_model_is_second_only_and_picks_an_original_action(tmp_path):
    driver = new_match(169194099, 0)
    path = tmp_path / "model.json"
    path.write_text(json.dumps(SecondPlacementModel(_features(1)).to_dict()))
    model = SecondPlacementModel.load(path)
    taken = []

    def choose(view, incumbent):
        stage = setup_stage(view)
        if stage == 2:
            slate = opening_slate(view, incumbent)
            recipe = max(slate, key=lambda c: c.recipe_score)
            assert candidate_features(recipe)[0] == recipe.recipe_score
            action = model.choose(view, incumbent)
            assert action is recipe.action or recipe.recipe_score - slate[0].recipe_score <= 0.015
            assert any(action is candidate for candidate in view.legal_actions)
            taken.append(stage)
            return action
        assert model.choose(view, incumbent) is incumbent
        return first_placement(view, incumbent, "recipe")

    play_setup(driver, choose)
    assert taken == [2]


def test_board_fold_fit_excludes_all_actions_and_streams_on_held_board():
    from copy import deepcopy

    from tools.second_placement_study import _cross_fit_model

    def row(board):
        return {
            "board": board,
            "first_pick": {"changed": board % 2 == 0},
            "slate": [
                {
                    "model_features": _features(variant),
                    "games": [{"won": variant == board, "focal_vp": 10 if variant == board else 5}],
                }
                for variant in range(4)
            ],
        }

    cases = [row(board) for board in range(3)]
    perturbed = deepcopy(cases)
    perturbed[1]["slate"][3]["games"][0] = {"won": True, "focal_vp": 10}
    assert _cross_fit_model(cases, 1) == _cross_fit_model(perturbed, 1)
    assert _cross_fit_model(cases, 0) != _cross_fit_model(perturbed, 0)
