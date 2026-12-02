"""Exercise the public portfolios and evaluator memory boundary."""

from dataclasses import replace

import pytest

from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.strategy_controller import LinearSelector, StrategyPolicy

_BUILDINGS = (Building(0, 0),)


def view(*actions, hand=(1, 1, 1, 2, 3), points=6, buildings=_BUILDINGS, roads=()):
    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0), (0, 1), (-1, 1)),
        ("ORE", "WHEAT", "WOOD", "BRICK"),
        (6, 5, 4, 3),
    )
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 22, has_rolled=True),
        (PublicPlayer(0, points, sum(hand), 0, longest_road=len(roads), played_knights=2),)
        + tuple(PublicPlayer(i, 5, 0, 0) for i in (1, 2, 3)),
        hand,
        (0, 0, 0, 0, 0),
        buildings,
        roads,
        board.tiles[-1].id,
        (*actions, Action("END_TURN")),
    )


@pytest.mark.parametrize(("goal", "expected"), (("production", 0), ("expansion", 1), ("finish", 2)))
def test_fixed_goals_choose_distinct_exact_roots(goal, expected):
    board_view = view(
        Action("BUILD_CITY", target=0),
        Action("BUILD_SETTLEMENT", target=3),
        Action("BUY_DEVELOPMENT_CARD"),
        roads=(Road(0, 0), Road(1, 0), Road(2, 0)),
    )
    action, _ = StrategyPolicy(goal).act(board_view)
    assert action is board_view.legal_actions[expected]


def test_expansion_ranks_an_accessible_port_against_plain_open_site():
    produce, port = Action("BUILD_SETTLEMENT", target=3), Action("BUILD_SETTLEMENT", target=4)
    board_view = view(
        produce,
        port,
        roads=tuple(Road(index, 0) for index in range(4)),
    )
    board_view = replace(
        board_view,
        board=replace(board_view.board, ports=(Port((4, 5), "ORE", 2),)),
    )
    action, _ = StrategyPolicy("expansion").act(board_view)
    assert action is port


def test_portfolio_bank_trade_can_fund_city_over_spending_on_a_card():
    trade = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 1, 0))
    buy = Action("BUY_DEVELOPMENT_CARD")
    board_view = view(trade, buy, hand=(4, 0, 1, 1, 3))
    action, _ = StrategyPolicy("production").act(board_view)
    assert action is trade


@pytest.mark.parametrize("goal", ("production", "expansion", "finish"))
def test_winning_knight_overrides_the_portfolio_before_rolling(goal):
    win, roll = Action("PLAY_KNIGHT_CARD"), Action("ROLL")
    board_view = view(points=8)
    board_view = replace(
        board_view,
        context=replace(board_view.context, kind="TURN", has_rolled=False),
        legal_actions=(roll, win),
        development=(1, 0, 0, 0, 0),
    )
    action, _ = StrategyPolicy(goal).act(board_view)
    assert action is win


def test_forced_setup_and_new_game_memory():
    city = Action("BUILD_CITY", target=0)
    selector = LinearSelector(((-1, 1, 0), (-1, 0, 0), (-1, -1, 0)))
    policy = StrategyPolicy(selector)
    first_view = view(city)
    first_action, first = policy.act(first_view)
    assert first_action is city
    assert first.portfolio == "production"

    low_ore_view = replace(
        first_view,
        board=BoardSpec.from_hexes(((0, 0), (1, 0)), ("WOOD", "BRICK"), (6, 5)),
        buildings=(Building(1, 0),),
    )
    _, same_game = policy.act(low_ore_view, first)
    assert same_game is first

    forced = Action("BUILD_ROAD", target=0)
    setup = replace(
        low_ore_view,
        context=replace(low_ore_view.context, kind="INITIAL_BUILD_ROAD", has_rolled=False),
        legal_actions=(forced,),
    )
    action, memory = policy.act(setup)
    assert action is forced
    assert memory is None
    _, fresh = policy.act(low_ore_view, memory)
    assert fresh.portfolio == "finish"


def test_strategy_does_not_change_initial_placement():
    initial = view()
    initial = replace(
        initial,
        context=replace(initial.context, kind="INITIAL_BUILD_SETTLEMENT", has_rolled=False),
        legal_actions=tuple(Action("BUILD_SETTLEMENT", target=v) for v in range(6)),
        buildings=(),
    )
    action, memory = StrategyPolicy("expansion").act(initial)
    assert action is PublicTurnPlannerPolicy().act(initial)
    assert memory is None


def test_trade_proposals_are_disabled_for_experiment_arm():
    assert StrategyPolicy("production").propose(view()) is None


@pytest.mark.parametrize("correlated", (False, True))
def test_screen_requires_board_held_out_context_gain_even_with_oracle_headroom(correlated):
    from tools.strategy_controller_study import FIXED, screen

    rows = []
    for board in range(12):
        for seat in range(4):
            preferred = "production" if seat < 2 else "expansion"
            context = (1 if seat < 2 else -1) if correlated else (1 if seat % 2 else -1)
            for arm in FIXED:
                rows.append(
                    {
                        "board_seed": board,
                        "seat": seat,
                        "arm": arm,
                        "won": arm == preferred,
                        "opening": {"production_edge": context, "expansion_access": 0},
                    }
                )
    summary = screen(range(12), rows)
    assert summary["oracle_wins"] == 48
    assert summary["best_fixed"] == "production"
    if correlated:
        assert summary["qualified_feature"] == "production_edge"
        assert summary["features"]["production_edge"]["extra_wins"] == 24
    else:
        assert summary["qualified_feature"] is None
        assert summary["features"]["production_edge"]["extra_wins"] == 0
