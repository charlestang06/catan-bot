"""The fourth seat preserves v8's actual sites, roads, and continuation planner."""

from dataclasses import replace

import pytest

from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game

# Frozen held-out boards with the first three opponents' settlement/road pairs.
CASES = (
    (946871000, ((8, 33), (21, 56), (18, 21)), ((13, 44), (4, 3)), (1, 0, 1, 1, 0)),
    (946871004, ((21, 56), (8, 33), (5, 19)), ((22, 27), (18, 21)), (1, 1, 1, 0, 0)),
)


def holdout_position(case):
    board, setup_prefix, _, _ = CASES[case]
    env = corrected_game(cache_observations=True)
    env.reset(seed=board)
    for seat, targets in enumerate(setup_prefix):
        for kind, target in zip(("BUILD_SETTLEMENT", "BUILD_ROAD"), targets, strict=True):
            view = env.observe()
            assert view.player_id == seat
            action = next(a for a in view.legal_actions if a.kind == kind and a.target == target)
            env.step(action)
    return env


@pytest.mark.parametrize(
    ("case", "reverse", "enabled"), [(0, False, True), (1, True, True), (1, False, False)]
)
def test_holdout_geometry_grant_and_stock_continuation(case, reverse, enabled):
    _, _, expected_stock, funded_grant = CASES[case]
    stock = PlannerPolicy(fourth_seat_road_grant=False)
    ordinary = holdout_position(case)
    for pair in expected_stock:
        for target in pair:
            move = stock.act(ordinary.observe())
            assert move.target == target
            ordinary.step(move)

    actor = PlannerPolicy() if enabled else PlannerPolicy(fourth_seat_road_grant=False)
    game = holdout_position(case)
    selected = tuple(reversed(expected_stock)) if reverse else expected_stock
    for pair in selected:
        for target in pair:
            view = game.observe()
            move = actor.act(view)
            assert move.target == target and any(move is a for a in view.legal_actions)
            assert actor.act(view) is move
            game.step(move)
    decision = actor.road_grant_decision
    if not enabled:
        assert decision is None and game.observe(3).hand == ordinary.observe(3).hand
        return
    assert decision.stock_pair == expected_stock and decision.selected_pair == selected
    assert decision.reversed == reverse and not actor.road_grant_fallback
    assert decision.stock_grant == ordinary.observe(3).hand
    assert game.observe(3).hand == (funded_grant if enabled else ordinary.observe(3).hand)
    assert game.observe(3).buildings == ordinary.observe(3).buildings
    assert game.observe(3).roads == ordinary.observe(3).roads
    assert actor.destination_plan.target == stock.destination_plan.target
    assert actor.destination_plan.route == stock.destination_plan.route

    rivals = [PlannerPolicy() for _ in range(3)]
    for _ in range(100):
        view = game.observe()
        if view.player_id == 3:
            assert actor.propose(view) == stock.propose(view)
            move = actor.act(view)
            assert move is stock.act(view)
            if view.context.kind == "PLAY_TURN" and view.context.has_rolled:
                break
        else:
            move = rivals[view.player_id].act(view)
        game.step(move)
    else:
        pytest.fail("fourth seat never received an ordinary post-roll turn")


def test_changed_menu_falls_back_to_the_parent_legal_action():
    game = holdout_position(1)
    actor = PlannerPolicy()
    game.step(actor.act(game.observe()))
    view = game.observe()
    planned = actor.road_grant_decision.selected_pair[0][1]
    restricted = replace(
        view, legal_actions=tuple(a for a in view.legal_actions if a.target != planned)
    )
    move = actor.act(restricted)
    assert actor.road_grant_fallback and any(move is a for a in restricted.legal_actions)
