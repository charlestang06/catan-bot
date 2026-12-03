from dataclasses import replace

import pytest
from test_immediate_turn_win import _view as knight_view
from test_monopoly_policy import _mono, _position
from test_turn_win_search import _view as finish_view

from colonist_rl.board import BoardSpec
from colonist_rl.contracts import ZERO, Action, Building, Road
from colonist_rl.planner.public_turn_planner import PublicTurnPlannerPolicy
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
    assert PlannerPolicy(unblock_before_roll=False).act(view) is view.legal_actions[1]


@pytest.mark.parametrize(
    ("owner", "robber_tile", "has_legal_knight", "play_knight"),
    (
        (0, 0, True, True),
        (1, 0, True, False),
        (0, 1, True, False),
        (0, 0, False, False),
    ),
)
def test_planner_unblocks_own_production_before_rolling(
    owner, robber_tile, has_legal_knight, play_knight
):
    from colonist_rl.planner import PlannerPolicy

    board = BoardSpec.from_hexes(((0, 0), (2, 0)), ("ORE", "DESERT"), (6, 0))
    roll, knight = Action("ROLL"), Action("PLAY_KNIGHT_CARD")
    view = replace(
        knight_view(points=7),
        board=board,
        buildings=(Building(board.tile_vertices[robber_tile][0], owner),),
        robber_tile=robber_tile,
        legal_actions=(roll, knight) if has_legal_knight else (roll,),
    )

    assert PlannerPolicy().act(view) is (knight if play_knight else roll)
    assert PlannerPolicy(unblock_before_roll=False).act(view) is roll


@pytest.mark.parametrize("has_monopoly", (False, True))
def test_planner_takes_the_trade_that_certifies_a_road_win(has_monopoly):
    from colonist_rl.planner import PlannerPolicy

    view = finish_view(points=8, bank=(8, 8, 8, 8, 8))
    trade = Action("MARITIME_TRADE", give=(0, 0, 0, 4, 0), receive=(0, 1, 0, 0, 0))
    buy = Action("BUY_DEVELOPMENT_CARD")
    monopoly = Action("PLAY_MONOPOLY", resource="WHEAT")
    development_actions = (monopoly,) if has_monopoly else ()
    end = Action("END_TURN")
    view = replace(
        view,
        hand=(1, 0, 1, 4, 1),
        development=(0, 0, int(has_monopoly), 0, 0),
        players=(
            replace(view.players[0], resource_count=7, longest_road=4, roads_left=11),
            *(replace(player, resource_count=16) for player in view.players[1:]),
        ),
        roads=tuple(Road(edge, 0) for edge in range(4)),
        legal_actions=(trade, buy, *development_actions, end),
    )
    planner = PlannerPolicy()
    assert PublicTurnPlannerPolicy().act(view) is (
        monopoly if has_monopoly else buy
    )
    assert planner.act(view) is trade

    road = Action("BUILD_ROAD", target=4)
    after = replace(
        view,
        context=replace(view.context, version=2),
        hand=(1, 1, 1, 0, 1),
        bank=(8, 7, 8, 12, 8),
        players=(replace(view.players[0], resource_count=4), *view.players[1:]),
        legal_actions=(road, *development_actions, end),
    )
    assert planner.act(after) is road


def test_planner_monopoly_picks_the_build_resource_over_the_largest_haul():
    from colonist_rl.planner import PlannerPolicy

    view = _position((0, 1, 0, 4, 0), ((0, 0, 0, 7, 4), ZERO, ZERO))
    assert PlannerPolicy().act(view) is _mono(view, "ORE")
    assert PublicTurnPlannerPolicy().act(view) is _mono(view, "WHEAT")


def test_planner_holds_an_early_low_value_monopoly_and_chooses_a_legal_road():
    from colonist_rl.planner import PlannerPolicy

    view = _position((1, 1, 0, 0, 0), ((1, 0, 0, 0, 0), ZERO, ZERO))
    road = Action("BUILD_ROAD", target=0)
    view = replace(view, legal_actions=(road, *view.legal_actions))
    assert PlannerPolicy().act(view) is road


def test_planner_building_ceiling_accounts_for_known_vp_and_setup():
    from colonist_rl.contracts import DEVELOPMENT_CARDS
    from colonist_rl.planner import PlannerPolicy
    from test_public_turn_planner_diagnostics import _view

    end = Action("END_TURN")
    view = _view(ZERO, (end,))
    # A path leaves seven candidate vertices beyond the starting settlement
    # and its neighbor, of which at most four can host additional buildings.
    board = BoardSpec((), tuple((i, 0) for i in range(9)),
                      tuple((i, i + 1) for i in range(8)), (), ())
    view = replace(view, board=board)
    planner = PlannerPolicy()
    proof = planner.building_point_ceiling(view)
    assert proof is not None
    assert (proof.buildings, proof.with_known, proof.needs_another_source) == (9, 9, True)

    development = tuple(int(kind == "VICTORY_POINT") for kind in DEVELOPMENT_CARDS)
    proof = planner.building_point_ceiling(replace(view, development=development))
    assert proof is not None
    assert (proof.buildings, proof.with_known, proof.needs_another_source) == (9, 10, False)

    setup = replace(view, context=replace(view.context, kind="BUILD_INITIAL_ROAD"))
    assert planner.building_point_ceiling(setup) is None
    assert planner.act(view) is end
