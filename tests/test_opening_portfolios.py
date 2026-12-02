"""Exercise the distinct public strategies and paired-label opening selector."""

from dataclasses import replace

import pytest

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.opening_portfolios import (
    ARMS,
    FEATURE_NAMES,
    OpeningPortfolio,
    fit_opening_selector,
    opening_features,
    road_options,
)
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy

BOARD = BoardSpec.from_hexes(
    ((0, 0), (1, 0), (0, 1), (-1, 1)),
    ("ORE", "WHEAT", "WOOD", "BRICK"),
    (6, 5, 4, 3),
)

BUILDINGS = (Building(0, 0),)


def position(
    *actions,
    hand=(1, 1, 1, 2, 1),
    points=6,
    roads=(),
    buildings=BUILDINGS,
    roads_left=15,
    played_knights=0,
):
    return Observation(
        0,
        BOARD,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 22, has_rolled=True),
        (
            PublicPlayer(
                0, points, sum(hand), 0, roads_left=roads_left, played_knights=played_knights
            ),
        )
        + tuple(PublicPlayer(i, 5, 0, 0) for i in (1, 2, 3)),
        hand,
        (0, 0, 0, 0, 0),
        buildings,
        tuple(Road(edge, 0) for edge in roads),
        BOARD.tiles[-1].id,
        (*actions, Action("END_TURN")),
    )


def test_road_specialist_connects_five_segment_bridge():
    bridge, spur, buy = (
        Action("BUILD_ROAD", 2),
        Action("BUILD_ROAD", 10),
        Action("BUY_DEVELOPMENT_CARD"),
    )
    view = position(spur, buy, bridge, roads=(0, 1, 3, 4))
    assert OpeningPortfolio("road").act(view) is bridge
    assert OpeningPortfolio("knight_city").act(view) is buy


def test_road_lookahead_respects_opponent_blockers_and_stock():
    view = position(roads=(0, 1, 3, 4), roads_left=1)
    _, unblocked = road_options(view)
    assert unblocked[2] == (5, 5)
    assert unblocked[10] == (2, 2)

    cutoff = replace(view, buildings=(*view.buildings, Building(3, 1)))
    _, blocked = road_options(cutoff)
    assert blocked[2] == (3, 3)

    _, next_road = road_options(
        replace(cutoff, players=(replace(view.players[0], roads_left=2), *view.players[1:]))
    )
    assert next_road[2] == (3, 6)


def test_knight_city_trades_into_city_before_buying_development():
    dev = Action("BUY_DEVELOPMENT_CARD")
    trade = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 0, 1))
    view = position(dev, trade, hand=(4, 0, 1, 2, 2))
    assert OpeningPortfolio("knight_city").act(view) is trade


@pytest.mark.parametrize("arm", ARMS)
def test_specialists_share_setup_and_honor_forced_actions(arm):
    view = position()
    setup = replace(
        view,
        buildings=(),
        context=replace(view.context, kind="BUILD_INITIAL_SETTLEMENT"),
        legal_actions=tuple(Action("BUILD_SETTLEMENT", i) for i in range(6)),
    )
    assert OpeningPortfolio(arm).act(setup) is PublicTurnPlannerPolicy().act(setup)

    lone = Action("ROLL")
    forced = replace(view, legal_actions=(lone,))
    assert OpeningPortfolio(arm).act(forced) is lone


@pytest.mark.parametrize("arm", ("expansion", "road", "knight_city"))
def test_immediately_winning_knight_survives_specialization(arm):
    view = position(points=8, played_knights=2)
    win, roll = Action("PLAY_KNIGHT_CARD"), Action("ROLL")
    pre_roll = replace(
        view,
        context=replace(view.context, kind="TURN", has_rolled=False),
        development=(1, 0, 0, 0, 0),
        legal_actions=(roll, win),
    )
    assert OpeningPortfolio(arm).act(pre_roll) is win


def test_opening_features_depend_on_positions_and_roll_overlap():
    low = position(buildings=(Building(0, 0), Building(6, 0)))
    tiles = (BOARD.tiles[0], replace(BOARD.tiles[1], number=6), *BOARD.tiles[2:])
    high = replace(
        low, board=replace(BOARD, tiles=tiles), buildings=(Building(1, 0), Building(2, 0))
    )
    low_features = dict(zip(FEATURE_NAMES, opening_features(low), strict=True))
    high_features = dict(zip(FEATURE_NAMES, opening_features(high), strict=True))
    assert low_features["joint_development"] == 0
    assert high_features["joint_development"] > 0


def test_fit_learns_different_win_forecasts_from_paired_terminal_labels():
    def opening(x):
        return (x,) + (0.0,) * (len(FEATURE_NAMES) - 1)

    rows = [opening(-1.0), opening(1.0)] * 32
    goals = ["road", "knight_city"] * 32
    wins = [tuple(arm == goal for arm in ARMS) for goal in goals]
    selector = fit_opening_selector(rows, wins)
    assert selector.select(opening(-0.5)) == "road"
    assert selector.select(opening(0.5)) == "knight_city"


def test_study_captures_all_placements_before_first_roll():
    from tools.opening_portfolio_study import _setup

    setup = _setup(169170099, 2)
    assert len(setup["setup_actions"]) == 4
    assert len(setup["roads"]) == len(setup["buildings"]) == 8
