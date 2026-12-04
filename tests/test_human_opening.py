from dataclasses import replace

import numpy as np

from colonist_rl.planner.human_opening import choose_opening, opening_features
from colonist_rl.simulator import corrected_game


def test_championship_policy_uses_legal_setup_menu_and_public_board():
    game = corrected_game()
    view = game.reset(37)
    for _ in range(16):
        incumbent = view.legal_actions[-1]
        move = choose_opening(view, incumbent)
        assert any(move is action for action in view.legal_actions)
        hidden = replace(view, hand=(4, 5, 6, 7, 8), development=(1, 0, 0, 0, 4))
        assert np.array_equal(opening_features(view), opening_features(hidden))
        assert choose_opening(hidden, incumbent) is move
        view = game.step(move).observation
    incumbent = view.legal_actions[0]
    assert opening_features(view) is None
    assert choose_opening(view, incumbent) is incumbent


def test_championship_setup_leaves_other_rule_sets_to_incumbent():
    first = corrected_game().reset(51)
    extended = replace(first, rules=replace(first.rules, victory_points=14))
    incumbent = first.legal_actions[-1]
    assert choose_opening(extended, incumbent) is incumbent
