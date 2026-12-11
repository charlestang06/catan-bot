from concurrent.futures import Future
from dataclasses import replace
from types import SimpleNamespace

import numpy as np

from catan_bot.adapters.colonist import turn_preview
from catan_bot.adapters.colonist.opening_preview import describe_opening
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, Building, DecisionContext, Observation, PublicPlayer
from catan_bot.planner.strategy_preview import (
    _after_project,
    _income,
    _timing,
    forecast_strategy,
    project_steps,
)
from catan_bot.planner.v9_planning import CITY, SITE, Plan, Quote, board_goals
from catan_bot.settlement_sites import connectable_road_edges


def position():
    return Observation(
        player_id=0,
        board=BoardSpec.standard(),
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 1, 1, 23, has_rolled=True),
        players=(PublicPlayer(0, 2, 2, 0, settlements_left=3),
                 *(PublicPlayer(i, 0, 0, 0) for i in range(1, 4))),
        hand=(1, 1, 0, 0, 0),
        development=ZERO,
        buildings=(Building(9, 0, 1), Building(29, 0, 1)),
        roads=(),
        robber_tile=0,
        legal_actions=(),
        bank=(18, 18, 19, 19, 19),
        development_cards_remaining=25,
    )


def test_off_turn_menu_is_only_a_hypothetical_purchase_menu():
    view = position()
    projected = turn_preview.projected_turn(view)
    assert projected.context.actor == projected.context.turn_owner == view.player_id
    assert projected.context.has_rolled
    assert {action.kind for action in projected.legal_actions} == {"BUILD_ROAD", "END_TURN"}
    assert view.legal_actions == ()
    assert view.context.actor == 1
    rolled = replace(view, context=replace(view.context, actor=0, turn_owner=0))
    assert turn_preview.projected_turn(rolled) is None


def test_search_refreshes_and_cannot_publish_an_old_recommendation(monkeypatch):
    jobs = []

    class Executor:
        def submit(self, fn):
            future = Future()
            jobs.append((fn, future))
            return future

        def shutdown(self, **_):
            pass

    monkeypatch.setattr(turn_preview, "ThreadPoolExecutor", lambda **_: Executor())
    messages = []
    controller = turn_preview.TurnPreview(lambda view: lambda: view.legal_actions[0],
                                          lambda *message: messages.append(message))
    view = position()
    view = replace(view, context=replace(view.context, actor=0, turn_owner=0, has_rolled=False))
    controller.observe(view)
    controller.observe(replace(view, context=replace(view.context, version=24)))
    assert len(jobs) == 1

    changed = replace(view, robber_tile=1)
    first_search, first = jobs[0]
    first.set_result(first_search())
    controller.observe(changed)
    assert len(jobs) == 2
    assert messages[-1][2] is None

    next_search, second = jobs[1]
    second.set_result(next_search())
    controller.observe(changed)
    assert "Build a road" in messages[-1][2]
    controller.observe(replace(changed, context=replace(changed.context, has_rolled=True)))
    assert messages[-1] == (None, None, None)
    controller.close()


def test_goal_names_project_and_suppresses_generic_hold():
    view = replace(position(), hand=(1, 0, 0, 0, 0))
    projected = turn_preview.projected_turn(view)
    assert projected.legal_actions == (Action("END_TURN"),)
    assert turn_preview.describe_move(projected, Action("END_TURN")) is None
    goal = turn_preview.select_goal(projected)
    headline, detail = turn_preview.describe_goal(projected, goal)
    assert headline in {"City upgrade", "Settlement", "Longest Road"}
    assert detail["missing"]


def test_opponents_turn_shows_goal_but_trade_rows_and_dialogs_hide_it():
    def unexpected_search(_):
        raise AssertionError("Compact256 should only search at our roll prompt")

    messages = []
    preview = turn_preview.TurnPreview(unexpected_search, lambda *message: messages.append(message))
    view = position()
    try:
        preview.observe(view)
        goal = messages[-1]
        assert goal[0] and goal[2] is None
        preview.observe(view, ui=SimpleNamespace(dialog_stage=None, trade_rows=(object(),)))
        assert messages[-1] == (None, None, None)
        preview.observe(view, ui=SimpleNamespace(dialog_stage="counter_cancel", trade_rows=()))
        assert len(messages) == 2
        preview.observe(view, ui=SimpleNamespace(dialog_stage=None, trade_rows=()))
        assert messages[-1] == goal
    finally:
        preview.close()


def test_strategy_keeps_close_destination_and_drops_a_blocked_route(monkeypatch):
    destination = Plan(SITE, 13, 10, 1, 1.4)
    upgrade = Plan(CITY, 9, None, 0, 1.5)
    quotes = [Quote(destination, Action("END_TURN"), 0.95, 1.0), Quote(upgrade, Action("END_TURN"), 1.0, 1.0)]
    monkeypatch.setattr(turn_preview, "strategic_goals", lambda _: quotes)
    view = turn_preview.projected_turn(position())
    assert turn_preview.select_goal(view, destination).plan == destination
    _, detail = turn_preview.describe_goal(view, quotes[0])
    assert detail["steps"][0]["label"] == "Build road"
    assert detail["missing"] == ["1 lumber", "1 brick", "1 wool", "1 grain"]
    quotes.pop(0)
    assert turn_preview.select_goal(view, destination).plan == upgrade


def test_follow_up_spends_first_build_and_collects_its_new_production():
    view = replace(position(), hand=(0, 0, 0, 2, 3))
    first = (Action(CITY, target=9),)
    second = (Action(CITY, target=29),)
    future = _after_project(view, Plan(CITY, 9, None, 0, 1.5), first)
    assert future.own_victory_points == view.own_victory_points + 1
    assert not any(plan.kind == CITY and plan.target == 9 for plan in board_goals(future))
    rolls = np.array([[5, 5, 6, 6]])
    original, boosted = _income(view, rolls), _income(future, rolls)
    assert _timing(view.hand, first, second, original, boosted).tolist() == [[0, 1]]
    assert _timing(view.hand, first, second, original, original).tolist() == [[0, 2]]


def test_real_forecast_shows_a_follow_up_and_distinguishes_joint_funding():
    view = turn_preview.projected_turn(replace(position(), hand=(0, 0, 0, 2, 3)))
    primary = Plan(CITY, 9, None, 0, 1.5)
    quote = Quote(primary, Action(CITY, target=9), 1.5, 1.0)
    forecast = forecast_strategy(view, primary)
    assert forecast.funding[0].majority_turn == 0
    assert forecast.follow_up is not None
    assert forecast.both.majority_turn != 0
    _, detail = turn_preview.describe_goal(view, quote, forecast=forecast)
    assert detail["steps"][0] == {"label": "Upgrade", "location": None}
    assert detail["steps"][1]["label"].startswith("Then ")
    assert detail["stats"] == ["+1 VP", "+1 card on 5, 6, 12"]
    assert detail["funding"] == "Funded now"
    assert all("timing" not in step for step in detail["steps"])


def test_funding_probability_matches_the_displayed_deadline():
    from catan_bot.planner.strategy_preview import _summary

    assert turn_preview._funding_text(_summary(np.array([1] * 20 + [5] * 12), 6)) == (
        "~60% chance to afford within 1 turn"
    )
    assert turn_preview._funding_text(_summary(np.array([3] * 8 + [7] * 24), 6)) == (
        "~25% chance to afford within 6 turns"
    )
    assert turn_preview._funding_text(_summary(np.array([7] * 32), 6)) == "No samples funded within 6 turns"


def test_opening_preview_preserves_the_selected_site_and_compares_legal_alternatives():
    view = replace(
        position(), context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 1),
        buildings=(), legal_actions=tuple(Action(SITE, target=i) for i in (9, 19, 29, 44)),
    )
    chosen = view.legal_actions[0]
    title, detail = describe_opening(view, chosen)
    assert title == "Settlement 1"
    pick, *options = detail["opening"]
    assert {"number": 6, "resource": "ore"} in pick["tiles"]
    assert len(options) == 2
    assert all(row["direction"] != pick["direction"] for row in options)

    seen = []
    preview = turn_preview.TurnPreview(None, lambda *args: seen.append(args))
    try:
        preview.show_opening(view, chosen)
        preview.observe(replace(view, context=replace(view.context, actor=1, turn_owner=1), legal_actions=()))
        assert len(seen) == 1 and seen[-1][0] == title
        preview.show_opening(view, None)
        assert seen[-1] == (None, None, None)
    finally:
        preview.close()


def test_opening_road_compares_each_direction_from_the_selected_settlement():
    view = position()
    roads = tuple(Action("BUILD_ROAD", edge) for edge, ends in enumerate(view.board.edges) if 9 in ends)
    view = replace(view, buildings=(view.buildings[0],), legal_actions=roads,
                   context=DecisionContext("BUILD_INITIAL_ROAD", 0, 0, 1))
    title, detail = describe_opening(view, roads[0])
    assert title == "Opening road 1"
    assert len(detail["opening"]) == len(roads)
    assert any("site" in fact.lower() for fact in detail["opening"][0]["metrics"])


def test_expansion_forecast_preserves_both_road_locations_before_the_settlement():
    view = position()
    plan = next(plan for plan in board_goals(view) if plan.kind == SITE and plan.roads == 2)
    first, second, settle = project_steps(view, plan)
    assert (first.target, second.target) == plan.path
    assert settle == Action(SITE, target=plan.target)
    assert first.target in connectable_road_edges(view.board, view.buildings, view.roads, view.player_id)
    assert not project_steps(view, replace(plan, target=view.buildings[0].vertex))
