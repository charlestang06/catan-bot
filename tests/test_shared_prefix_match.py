from copy import deepcopy

from colonist_rl.joint_strategy import GuardedStrategy
from tools.joint_strategy_match import ChanceTape, finish_game, new_match, play_setup
from tools.shared_prefix_match import finish_matched


def test_shared_prefix_forks_reproduce_independent_matches_and_identical_arms():
    driver = new_match(119, 2, "mixed")
    play_setup(driver, "raw")
    tape = ChanceTape(1194, driver)
    choices = {"raw": "raw", "repeat": "raw", "knight": "knight_city"}
    expected = {
        goal: finish_game(deepcopy(driver), GuardedStrategy(goal), deepcopy(tape))
        for goal in ("raw", "knight_city")
    }
    assert expected["raw"]["trace_sha256"] != expected["knight_city"]["trace_sha256"]
    completed, steps = finish_matched(
        driver, tape, {arm: GuardedStrategy(goal) for arm, goal in choices.items()}
    )
    assert completed == {arm: expected[goal] for arm, goal in choices.items()}
    assert steps < sum(g["steps"] - 16 for g in completed.values())
