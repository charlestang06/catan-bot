from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.board import BoardSpec
from colonist_rl.contracts import Action, Building, ResourceBelief
from colonist_rl.planner.v9 import V9Policy
from colonist_rl.planner.v9_robber import (
    RobberPolicy,
    _buy,
    _forecast_income,
    _hidden_finish,
    _income_by_tile,
    robber_values,
)
from colonist_rl.planner.v9_robber_neural_value import RobberNeuralValuePolicy
from colonist_rl.simulator import corrected_game


def menu():
    initial = corrected_game().reset(21)
    board = BoardSpec.from_hexes([(0, 0), (3, 0), (6, 0)], ["ORE", "WHEAT", "DESERT"], [6, 6, 0])
    owner = initial.player_id
    players = tuple(replace(p, victory_points=2, resource_count=1) for p in initial.players)
    wood, ore = (owner + 1) % 4, (owner + 2) % 4
    beliefs = tuple(
        ResourceBelief(p.player_id, h, h, h, (0,) * 5, True)
        for p in players
        if p.player_id != owner
        for h in [(0, 0, 0, 0, 1) if p.player_id == ore else (1, 0, 0, 0, 0)]
    )
    actions = tuple(
        Action("MOVE_ROBBER", target=tile, partner=v) for tile in (0, 1) for v in (wood, ore)
    )
    return replace(
        initial,
        board=board,
        robber_tile=2,
        players=players,
        beliefs=beliefs,
        hand=(0, 0, 0, 2, 2),
        buildings=(
            Building(board.tile_vertices[0][0], owner),
            Building(board.tile_vertices[1][0], wood, 2),
        ),
        context=replace(
            initial.context, actor=owner, turn_owner=owner, kind="MOVE_ROBBER", has_rolled=True
        ),
        legal_actions=actions,
    )


def test_exact_steal_that_finances_focal_winning_city_is_valued_before_other_seats():
    v = menu()
    players = tuple(
        replace(p, victory_points=9) if p.player_id == v.player_id else p for p in v.players
    )
    v = replace(v, players=players)
    scores = robber_values(v)
    assert scores[v.legal_actions[1]] == scores[v.legal_actions[3]] == 1
    assert scores[v.legal_actions[0]] < scores[v.legal_actions[1]]
    move = RobberPolicy().act(v)
    assert any(move is x for x in v.legal_actions) and move.partner == v.legal_actions[1].partner
    assert robber_values(replace(v, legal_actions=v.legal_actions[::-1])) == scores


def test_tile_denial_uses_actual_number_blockages_and_all_seats():
    v = menu()
    income = _income_by_tile(v)
    forecast = _forecast_income(v, v.legal_actions, income)
    actor = v.player_id
    victim = v.legal_actions[0].partner
    assert forecast[0, :, 1, actor, 4].sum() == 0
    assert forecast[2, :, 1, actor, 4].sum() == 5
    assert forecast[0, :, 1, victim, 3].sum() == 10
    assert forecast[2, :, 1, victim, 3].sum() == 0
    costs = robber_values(v)
    assert costs[v.legal_actions[2]] > costs[v.legal_actions[0]]


@pytest.mark.parametrize("policy_type", [RobberPolicy, RobberNeuralValuePolicy])
def test_inconsistent_exact_victim_hand_preserves_the_incumbent_move(policy_type):
    view = menu()
    victim = view.legal_actions[0].partner
    players = tuple(
        replace(p, resource_count=2) if p.player_id == victim else p for p in view.players
    )
    view = replace(view, players=players)
    assert not robber_values(view)
    assert policy_type().act(view) is V9Policy().act(view)


def test_bank_projection_reserves_the_recipe_and_respects_resource_supply():
    ratios = np.array([2, 4, 4, 4, 4])
    hands = np.array([[2, 0, 0, 2, 2], [1, 0, 0, 2, 2]])
    city = (0, 0, 0, 2, 3)
    can, remaining = _buy(hands, city, ratios, (5,) * 5)
    assert can.tolist() == [True, False] and not remaining[0].any()
    assert not _buy(hands, city, ratios, (5, 5, 5, 5, 0))[0].any()
    # Two wood cannot both pay the wood in a settlement and supply the port exchange.
    assert not _buy(np.array([[2, 1, 0, 1, 0]]), (1, 1, 1, 1, 0), ratios, None)[0].any()


def test_blind_winning_development_draw_and_non_robber_phases():
    v = menu()
    assert 0 < _hidden_finish(v, v.player_id, 9, 0, draw=True) < 1
    assert _hidden_finish(v, v.player_id, 8, 0, draw=True) == 0
    initial = corrected_game().reset(21)
    policy = RobberPolicy()
    assert policy.act(initial) is V9Policy().act(initial)
    assert not robber_values(initial) and not policy.search_counts["robber_menus"]
