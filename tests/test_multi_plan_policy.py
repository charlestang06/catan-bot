from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.multi_plan_policy import MultiPlanPolicy, compose_scores, recipe_placement
from colonist_rl.opening_position_value import setup_stage
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from tools.joint_strategy_match import new_match, play_setup


def test_score_adjustments_use_the_same_base_for_each_goal():
    scorer = compose_scores(
        (lambda v, p, score: score + 30, lambda v, p, score: score + score // 10)
    )
    assert scorer(None, None, 100) == 140


def test_recipe_changes_only_original_setup_settlement_options():
    driver = new_match(141, 1)
    raw = PublicTurnPlannerPolicy()
    stages = []

    def actor(view, incumbent):
        action = recipe_placement(view, incumbent)
        assert any(action is entry for entry in view.legal_actions)
        stage = setup_stage(view)
        if stage is None:
            assert action is incumbent is raw.act(view)
        else:
            stages.append(stage)
        return action

    play_setup(driver, actor)
    assert stages == [1, 2]


def test_empty_overlay_preserves_the_guarded_exact_action():
    driver = new_match(141, 1)
    play_setup(driver)
    view = driver.view
    assert MultiPlanPolicy().act(view) is GuardedStrategy("raw").act(view)
