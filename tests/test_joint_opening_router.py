"""Test frozen public opening preferences and exact-menu behavior."""

import json

import pytest

from colonist_rl.joint_opening_router import (
    FIRST_FEATURES,
    SETUP_FEATURES,
    JointOpeningBundle,
    Preference,
    fit_preference,
)
from colonist_rl.joint_strategy import first_placement
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game


def test_ridge_learns_paired_signed_preference():
    x = [(-1.0, 1.0), (1.0, 1.0)] * 8
    y = [-0.6, 0.4] * 8
    model = fit_preference(x, y, strength=1.0)
    assert model.value((-1.0, 1.0)) < 0
    assert model.value((1.0, 1.0)) > 0


def test_equal_weight_halves_are_invariant_to_duplicate_opening():
    reference = fit_preference([(-1.0,), (1.0,)], [0.0, 1.0], strength=1.0)
    repeated = fit_preference(
        [(-1.0,), (1.0,), (1.0,)], [0.0, 1.0, 1.0], strength=1.0, weights=(1.0, 0.5, 0.5)
    )
    assert repeated.value((1.0,)) == pytest.approx(reference.value((1.0,)))


def test_bundle_round_trip_and_first_pick_preserve_exact_menu(tmp_path):
    board = corrected_game()
    view = board.reset(seed=169190099)
    incumbent = PublicTurnPlannerPolicy().act(view)
    bundle = JointOpeningBundle(
        Preference(0.1, (0.0,) * len(SETUP_FEATURES)),
        Preference(-0.1, (0.0,) * len(FIRST_FEATURES)),
    )
    path = tmp_path / "frozen.json"
    path.write_text(json.dumps(bundle.to_dict()))
    frozen = JointOpeningBundle.load(path)
    assert frozen == bundle
    assert frozen.choose_first(view, incumbent) is incumbent

    recipe = first_placement(view, incumbent, "recipe")
    assert recipe is not incumbent
    prefer_recipe = JointOpeningBundle(bundle.setup, Preference(0.1, bundle.first.coefficients))
    assert prefer_recipe.choose_first(view, incumbent) is recipe

    path.write_text(
        json.dumps({**bundle.to_dict(), "setup_features": list(reversed(SETUP_FEATURES))})
    )
    with pytest.raises(ValueError, match="feature"):
        JointOpeningBundle.load(path)


def test_balanced_calibration_schedule_rotates_seats_on_each_table():
    from collections import Counter

    from tools.joint_opening_router_study import BOARDS, assignments

    scheduled = list(assignments(BOARDS))
    assert len(scheduled) == 40
    assert all(
        count == 5 for count in Counter((seat, table) for _, seat, table in scheduled).values()
    )


def test_outer_fold_targets_and_models_exclude_every_held_board_label():
    from copy import deepcopy

    from tools.joint_opening_router_study import _fold

    def case(b):
        return {
            "board": b,
            "collapsed": False,
            "first_menu": {"features": (float(b),) * len(FIRST_FEATURES)},
            "openings": {
                p: {
                    "features": (float(b + offset),) * len(SETUP_FEATURES),
                    "games": {
                        goal: [{"won": (b + offset + j) % 3 == 0, "focal_vp": 6 + offset}]
                        for j, goal in enumerate(("raw", "knight_city"))
                    },
                }
                for offset, p in enumerate(("raw", "recipe"))
            },
        }

    cases = [case(board) for board in range(4)]
    adversarial = deepcopy(cases)
    for opening in adversarial[2]["openings"].values():
        for games in opening["games"].values():
            games[0] = {"won": not games[0]["won"], "focal_vp": 9}
    assert _fold(cases, 2) == _fold(adversarial, 2)
    assert _fold(cases, 1) != _fold(adversarial, 1)
