from dataclasses import replace

import numpy as np

from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_table_draft import (
    _after_purchase,
    _grants,
    _project,
    choose_table_draft,
)
from colonist_rl.simulator import corrected_game


def test_projects_complete_snake_from_each_seat_and_passes_live_roads_through():
    game = corrected_game()
    view = game.reset(740395096)
    stock = DiscardValuePolicy()
    menus = []
    for _ in range(16):
        incumbent = stock.act(view)
        if setup_stage(view):
            menus.append((view, incumbent))
        else:
            assert choose_table_draft(view, incumbent) is incumbent
        view = game.step(incumbent).observation

    actual = [(v.player_id, move.target) for v, move in menus]
    for start, (view, incumbent) in enumerate(menus):
        buildings, roads, forecast = _project(view, incumbent)
        assert forecast == actual[start:]
        assert len({b.vertex for b in buildings}) == len({r.edge for r in roads}) == 8
        assert all(sum(b.owner == i for b in buildings) == 2 for i in range(4))
        decision = choose_table_draft(view, incumbent)
        assert any(decision is choice for choice in view.legal_actions)
    final, incumbent = menus[-1]
    assert (
        choose_table_draft(replace(final, bank=None, beliefs=()), incumbent) in final.legal_actions
    )


def test_grants_use_observed_hands_and_unknown_grants_are_order_invariant():
    game = corrected_game()
    view = game.reset(740395096)
    while len(view.buildings) != 7:
        view = game.step(view.legal_actions[0]).observation
    seat = next(
        p.player_id
        for p in view.players
        if sum(b.owner == p.player_id for b in view.buildings) == 2
    )
    homes = [b.vertex for b in view.buildings if b.owner == seat]
    exact = next(b for b in view.beliefs if b.player_id == seat)
    assert _grants(view, seat, homes)[0].tolist() == list(exact.lower)
    unknown = replace(view, beliefs=())
    assert sorted(map(tuple, _grants(unknown, seat, homes))) == sorted(
        map(tuple, _grants(unknown, seat, homes[::-1]))
    )
    # A future projected second settlement has a definite chronological grant.
    first_only = replace(view, buildings=tuple(b for b in view.buildings if b.vertex != homes[-1]))
    np.testing.assert_array_equal(
        _grants(first_only, seat, homes)[0],
        board_production(view.board).by_site_and_roll[homes[-1]].sum(0),
    )


def test_port_funding_charges_whole_exchanges_and_preserves_recipe():
    hands = np.array([[4, 0, 0, 2, 1], [3, 0, 0, 2, 1], [0, 0, 0, 2, 3]])
    affordable, balance = _after_purchase(
        hands, np.array([0, 0, 0, 2, 3]), np.array([2, 4, 4, 4, 4])
    )
    assert affordable.tolist() == [True, False, True]
    assert balance[0].tolist() == balance[2].tolist() == [0, 0, 0, 0, 0]
