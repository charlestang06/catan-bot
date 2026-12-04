import json
from pathlib import Path

import numpy as np

from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from colonist_rl.planner.v10_open_expert import (
    _COEFFICIENT,
    _score_pairs,
    choose_expert_open,
    pair_features,
)
from colonist_rl.simulator import corrected_game


def test_pair_features_match_the_public_archive_schema_and_frozen_score():
    from runpy import run_path

    study = Path(__file__).resolve().parents[1] / "docs/experiments/v10-open-expert"
    fit = run_path(str(study / "fit.py"))
    assert json.loads((study / "fit.json").read_text())["coefficients"] == _COEFFICIENT.tolist()
    game = corrected_game()
    view = game.reset(925713)
    while setup_stage(view) != 2:
        view = game.step(view.legal_actions[0]).observation
    home = next(b.vertex for b in view.buildings if b.owner == view.player_id)
    options = opening_slate(view, view.legal_actions[0], include_remaining=True)
    for option in options:
        features = pair_features(view.board, home, option.action.target)
        np.testing.assert_allclose(features, fit["stored_features"](option.features))
        np.testing.assert_allclose(
            features @ _COEFFICIENT, _score_pairs(view.board)[home, option.action.target]
        )


def test_all_eight_picks_return_an_original_action_and_roads_pass_through():
    game = corrected_game()
    view = game.reset(925715)
    for _ in range(16):
        incumbent = view.legal_actions[0]
        action = choose_expert_open(view, incumbent)
        if setup_stage(view):
            assert any(action is legal for legal in view.legal_actions)
        else:
            assert action is incumbent
        view = game.step(action).observation
