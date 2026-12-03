from dataclasses import replace
from unittest.mock import patch

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import Road
from colonist_rl.planner.road_opening_plan import choose_opening_road, plan_setup_road
from colonist_rl.planner.road_plan_value import price_expansion_sites
from colonist_rl.simulator import FourPlayerGame


def opening_position():
    game = FourPlayerGame(corrected_topology=True)
    game.reset(255)
    game.step(next(a for a in game.observe().legal_actions if a.target == 18))
    return game.observe()


def test_first_road_preserves_validated_settlement_route_and_forecast():
    view = opening_position()
    ordinary = next(a for a in view.legal_actions if a.target == 22)
    plan = choose_opening_road(view, ordinary)
    assert plan.action is next(a for a in view.legal_actions if a.target == 21)
    assert (plan.target, plan.connector) == (39, 51)
    assert (plan.score, plan.incumbent_score) == (11.609375, 5.46875)
    without_beliefs = replace(view, beliefs=(), events=(), bank=None)
    assert choose_opening_road(without_beliefs, ordinary) == plan


def test_opening_fallback_skips_draft_forecasts():
    view = opening_position()
    inland = next(a for a in view.legal_actions if a.target == 22)
    harbor = next(a for a in view.legal_actions if a.target == 21)
    with patch("colonist_rl.planner.road_opening_plan._forecast_draft", side_effect=AssertionError):
        for observed, ordinary in (
            (view, harbor),
            (replace(view, rules=RulesConfig.extended()), inland),
            (replace(view, roads=(Road(21, view.player_id),)), inland),
            (replace(view, legal_actions=(inland,)), inland),
        ):
            plan = choose_opening_road(observed, ordinary)
            assert plan.action is ordinary
            assert plan.target is None and plan.connector is None


def test_funding_uses_the_remaining_road_count_and_actual_cards():
    view = replace(opening_position(), roads=(Road(21, 0),), hand=(1, 1, 1, 1, 0))
    connected = price_expansion_sites(view, (39, 15), roads_to_pay=0)
    connector = price_expansion_sites(view, (39, 15))
    distant = price_expansion_sites(view, (39, 15), roads_to_pay=2)
    assert connected[39].settles_now and not connector[39].settles_now
    assert connected[39].score > connector[39].score > distant[39].score
    assert (connector[39].score, connector[15].score) == (11.25, 10.875)


def test_rival_preemption_only_affects_sites_exposed_before_the_focal_player_can_buy():
    view = opening_position()
    rival = 1
    occupied = next(i for i, ends in enumerate(view.board.edges) if 39 in ends and i != 51)
    players = tuple(
        replace(p, resource_count=4) if p.player_id == rival else p for p in view.players
    )
    view = replace(
        view, roads=(Road(21, 0), Road(occupied, rival)), players=players, hand=(1, 1, 0, 0, 0)
    )
    prices = price_expansion_sites(view, [39, 15])
    assert prices[39].rival_can_preempt and not prices[15].rival_can_preempt
    ready = replace(view, hand=(2, 2, 1, 1, 0))
    assert not price_expansion_sites(ready, [39])[39].rival_can_preempt


def _setup_prefix(seed, targets):
    game = FourPlayerGame(corrected_topology=True)
    game.reset(seed)
    for target in targets:
        view = game.observe()
        game.step(next(a for a in view.legal_actions if a.target == target))
    return game.observe()


def test_ordinary_first_road_gets_an_exact_site_and_legacy_override_keeps_its_site():
    view = opening_position()
    ordinary = next(a for a in view.legal_actions if a.target == 21)
    plan = plan_setup_road(view, ordinary)
    assert plan.action is ordinary
    (tip,) = set(view.board.edges[ordinary.target]) - {18}
    assert set(view.board.edges[plan.connector]) == {plan.target, tip}

    inland = next(a for a in view.legal_actions if a.target == 22)
    legacy = choose_opening_road(view, inland)
    integrated = plan_setup_road(view, inland)
    assert integrated.action is legacy.action
    assert (integrated.target, integrated.connector) == (legacy.target, legacy.connector)


def test_fourth_seat_free_roads_keep_independent_concrete_destinations():
    view = _setup_prefix(0, (30, 39, 10, 12, 42, 55, 36, 47, 14))
    assert view.player_id == 3
    duplicate = next(a for a in view.legal_actions if a.target == 48)
    first_road = next(r.edge for r in view.roads if r.owner == view.player_id)
    assert set(view.board.edges[first_road]) & set(view.board.edges[duplicate.target]) == {37}
    plan = plan_setup_road(view, duplicate, prior_target=38)
    assert plan.action is next(a for a in view.legal_actions if a.target == 16)
    assert (plan.target, plan.connector, plan.alternate_target, plan.alternate_connector) == (
        12,
        15,
        38,
        49,
    )
    assert not set(view.board.edges[first_road]) & set(view.board.edges[plan.action.target])
    assert set(view.board.edges[plan.connector]) & set(view.board.edges[plan.action.target])
    assert set(view.board.edges[plan.alternate_connector]) & set(view.board.edges[first_road])
    old = replace(view, beliefs=(), events=(), bank=None, hand=(0, 0, 0, 0, 0))
    assert plan_setup_road(old, duplicate, prior_target=38) == plan


def test_return_road_with_no_site_and_unsupported_roots_keep_legal_incumbent():
    view = _setup_prefix(1, (16, 25, 8, 33, 26, 31, 42, 55, 44))
    ordinary = next(a for a in view.legal_actions if a.target == 57)
    for observed in (
        replace(view, legal_actions=(ordinary,)),
        replace(view, rules=RulesConfig.extended()),
        replace(view, roads=()),
    ):
        result = plan_setup_road(observed, ordinary, prior_target=2)
        assert result.action is ordinary
        assert result.target is result.connector is result.alternate_target is None
