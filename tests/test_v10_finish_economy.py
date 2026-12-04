from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import CITY, EMPTY, city_position

from colonist_rl.contracts import Action, Building
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.planner.v10_finish_economy import (
    _arrivals,
    _debit,
    _finish_scores,
    choose_finish_economy,
)


def two_upgrades():
    view = city_position((CITY, EMPTY, EMPTY, EMPTY), points=(8, 5, 4, 3))
    return replace(
        view,
        development_cards_remaining=0,
        buildings=(Building(2, 0), Building(10, 0)),
        legal_actions=(
            Action("END_TURN"),
            Action("BUILD_CITY", target=2),
            Action("BUILD_CITY", target=10),
        ),
    )


def test_scores_the_following_upgrade_using_the_production_built_by_the_first():
    view = two_upgrades()
    wait, productive, barren = view.legal_actions
    scores = _finish_scores(
        view, view.legal_actions, view.players[0], view.players[1:], board_production(view.board)
    )
    assert scores[productive] > scores[wait] > scores[barren]
    assert choose_finish_economy(view, barren) == productive


def test_arrival_and_payment_require_whole_maritime_lots_and_preserve_ingredients():
    hand = np.array([[2, 0, 0, 2, 2], [2, 0, 0, 2, 2], [1, 1, 0, 2, 2]], float)
    rates = np.array([[1, 0, 0, 0, 0]] * 3)
    ratios = np.array([[2, 4, 4, 4, 4], [4, 4, 4, 4, 4], [2, 2, 4, 4, 4]])
    recipe = np.tile(CITY, (3, 1, 1))
    wait = _arrivals(hand, rates, recipe, ratios)[:, 0]
    np.testing.assert_array_equal(wait, [0, 2, 1])
    np.testing.assert_allclose(
        _debit(hand + rates * wait[:, None], recipe[:, 0, :], ratios, rates),
        [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0], [0, 1, 0, 0, 0]],
    )


def test_piece_limit_prevents_hypothetical_second_city():
    view = two_upgrades()
    _, good, bad = view.legal_actions
    view = replace(view, players=(replace(view.players[0], cities_left=1), *view.players[1:]))
    q = _finish_scores(
        view, view.legal_actions, view.players[0], view.players[1:], board_production(view.board)
    )
    assert q[good] == q[bad]


def test_existing_winning_line_and_out_of_scope_turn_are_preserved():
    view = two_upgrades()
    _, good, bad = view.legal_actions
    view = replace(view, hand=(0, 0, 0, 4, 6))
    assert choose_finish_economy(view, bad) == bad
    assert (
        choose_finish_economy(replace(view, context=replace(view.context, has_rolled=False)), bad)
        == bad
    )
    terminal = replace(
        view, players=(replace(view.players[0], victory_points=9), *view.players[1:])
    )
    assert choose_finish_economy(terminal, good) == good
