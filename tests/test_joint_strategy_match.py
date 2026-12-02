from copy import deepcopy

from colonist_rl.joint_strategy import GuardedStrategy, first_placement
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from tools.joint_strategy_match import ChanceTape, new_match, play_setup


def test_completed_setup_keeps_four_focal_actions_and_exact_first_nominee():
    driver = new_match(81, 2)
    view, journal = play_setup(driver, "recipe")
    assert view.player_id == 2
    assert len(view.buildings) == len(view.roads) == 8
    assert sum(row["actor"] == 2 for row in journal) == 4
    assert driver.view.context.kind not in ("BUILD_INITIAL_ROAD", "BUILD_INITIAL_SETTLEMENT")


def test_placement_does_not_override_the_second_legal_menu():
    driver = new_match(81, 0)
    raw = PublicTurnPlannerPolicy()
    while True:
        view = driver.view
        action = raw.act(view) if view.player_id == 0 else driver.opponent_action()
        if (
            view.player_id == 0
            and view.context.kind == "BUILD_INITIAL_SETTLEMENT"
            and any(b.owner == 0 for b in view.buildings)
        ):
            assert first_placement(view, action, "recipe") is action
            break
        driver.step(action)


def test_keyed_roll_ignores_prior_engine_randomness_and_deck_copy_is_matched():
    left = new_match(81, 0)
    play_setup(left)
    right = deepcopy(left)
    left_tape = ChanceTape(515, left)
    right_tape = ChanceTape(515, right)
    assert left.env.game.state.development_listdeck == right.env.game.state.development_listdeck
    right.env._rng_state = new_match(122, 1).env._rng_state
    for driver, tape in ((left, left_tape), (right, right_tape)):
        view = driver.view
        roll = next(a for a in view.legal_actions if a.kind == "ROLL")
        tape.step(driver, view, roll)
    assert left_tape.rolls == right_tape.rolls and len(left_tape.rolls) == 1


def test_every_guarded_strategy_returns_exact_setup_action():
    view = new_match(81, 0).view
    raw = PublicTurnPlannerPolicy().act(view)
    assert GuardedStrategy("raw").act(view) is raw
    assert GuardedStrategy("knight_city").act(view) is raw
