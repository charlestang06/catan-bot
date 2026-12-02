from dataclasses import replace

from test_immediate_turn_win import _view as knight_view
from test_turn_win_search import _view as finish_view

from colonist_rl.contracts import Action, Road
from tools.joint_strategy_match import new_match, play_setup


def test_planner_uses_recipe_for_both_settlements_on_live_setup():
    from colonist_rl.planner import PlannerPolicy

    driver = new_match(169198001, 0, "mixed")
    planner = PlannerPolicy()

    def choose(view, _incumbent):
        action = planner.act(view)
        assert any(action is option for option in view.legal_actions)
        return action

    _, setup = play_setup(driver, choose)
    focal = [entry for entry in setup if entry["actor"] == 0]
    assert [entry["action"]["target"] for entry in focal] == [15, 20, 43, 58]
    assert all(entry["action"] == entry["incumbent"] for entry in focal[1::2])


def test_planner_claims_winning_largest_army_before_rolling():
    from colonist_rl.planner import PlannerPolicy

    view = knight_view()
    assert PlannerPolicy().act(view) is view.legal_actions[1]


def test_planner_takes_the_trade_that_certifies_a_road_win_before_a_card_purchase():
    from colonist_rl.planner import PlannerPolicy

    view = finish_view(points=8, bank=(8, 8, 8, 8, 8))
    trade = Action("MARITIME_TRADE", give=(0, 0, 0, 4, 0), receive=(0, 1, 0, 0, 0))
    buy = Action("BUY_DEVELOPMENT_CARD")
    end = Action("END_TURN")
    view = replace(
        view,
        hand=(1, 0, 1, 4, 1),
        players=(
            replace(view.players[0], resource_count=7, longest_road=4, roads_left=11),
            *(replace(player, resource_count=16) for player in view.players[1:]),
        ),
        roads=tuple(Road(edge, 0) for edge in range(4)),
        legal_actions=(trade, buy, end),
    )
    planner = PlannerPolicy()
    assert PlannerPolicy(turn_proof=False).act(view) is buy
    assert planner.act(view) is trade

    road = Action("BUILD_ROAD", target=4)
    after = replace(
        view,
        context=replace(view.context, version=2),
        hand=(1, 1, 1, 0, 1),
        bank=(8, 7, 8, 12, 8),
        players=(replace(view.players[0], resource_count=4), *view.players[1:]),
        legal_actions=(road, end),
    )
    assert planner.act(after) is road
