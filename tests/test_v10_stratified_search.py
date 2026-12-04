from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import EMPTY, city_position

from colonist_rl.contracts import Action, Building
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.planner.v9_search import search_values
from colonist_rl.planner.v10_stratified_search import (
    SCENARIOS,
    StratifiedSearchPlanner,
    _StratifiedScenarios,
)


def spending_position():
    v = city_position(((0, 0, 1, 2, 3), EMPTY, EMPTY, EMPTY))
    return replace(
        v,
        buildings=(Building(14, 0), Building(32, 0)),
        legal_actions=(
            Action("END_TURN"),
            Action("BUY_DEVELOPMENT_CARD"),
            Action("BUILD_CITY", 14),
            Action("BUILD_CITY", 32),
        ),
    )


def test_all_numbers_have_their_exact_production_in_every_rotation():
    v = spending_position()
    board = v.board
    desert = next(t.id for t in board.tiles if not t.number)
    pips = board_production(board).pips
    incomes = SCENARIOS.income(board, desert)
    probabilities = (2, 4, 6, 8, 10, 12, 10, 8, 6, 4, 2)
    for turn in range(5):
        np.testing.assert_array_equal(
            np.bincount(SCENARIOS.dice[:, turn].ravel())[2:], probabilities
        )
        np.testing.assert_array_equal(incomes[:, :, turn].sum(axis=(1, 2)), 2 * pips)


def test_production_crossing_seven_and_two_discards_are_applied_in_order():
    scenarios = _StratifiedScenarios()
    scenarios.dice = np.array([[[5, 7, 6, 7]], [[7, 5, 7, 6]]])
    actual = np.array([[6, 0, 0, 0, 0], [6, 0, 0, 0, 0]])
    income = np.zeros((2, 1, 4, 5), dtype=int)
    income[0, 0, :, 0] = [4, 0, 5, 0]
    income[1, 0, :, 0] = [0, 4, 0, 5]
    scenarios.apply_rolls(actual, income, np.arange(2), 0, 7)
    assert list(actual[:, 0]) == [5, 10]


def test_robber_block_ends_after_the_first_hypothetical_seven():
    board = spending_position().board
    desert = next(t.id for t in board.tiles if not t.number)
    tile = next(t for t in board.tiles if t.number == 9)
    vertex = board.tile_vertices[tile.id][0]
    loss = SCENARIOS.income(board, desert)[vertex] - SCENARIOS.income(board, tile.id)[vertex]
    sums = SCENARIOS.dice.reshape(18, -1)
    expected = (sums == 9) & (np.cumsum(sums == 7, axis=1) == 0)
    np.testing.assert_array_equal(loss.sum(axis=-1).reshape(18, -1), expected)
    assert expected.any() and ((sums == 9) & ~expected).any()


def test_pinned_purchase_search_values_and_separate_challenger():
    v = spending_position()
    # Captured independently with the unmodified pinned search implementation.
    original = [
        float.fromhex(h)
        for h in (
            "0x1.31105e43c9694p+2",
            "0x1.1af0818a503c1p+2",
            "0x1.3ebe07bc07758p+2",
            "0x1.3aa55081470cbp+2",
        )
    ]
    scores = search_values(v)
    np.testing.assert_allclose([scores[a] for a in v.legal_actions], original, rtol=1e-13)
    challenger = StratifiedSearchPlanner()._purchase_values(v)
    assert tuple(scores) == tuple(challenger) == v.legal_actions
    assert challenger != scores
    assert search_values(v) == scores
