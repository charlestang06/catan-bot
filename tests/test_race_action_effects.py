from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.contracts import Action
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.race_action_effects import (
    END,
    board_jobs,
    candidate_indices,
    model_inputs,
    paired_outcomes,
    rank_metrics,
)
from colonist_rl.race_ssl import post_roll_decision, public_forecast_view
from colonist_rl.simulator import corrected_game


def _live_buy_root():
    env = corrected_game()
    view = env.reset(7)
    policies = [HeuristicPolicy(38 + seat) for seat in range(4)]
    for _ in range(140):
        if post_roll_decision(view) and any(
            a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions
        ):
            return env, public_forecast_view(view)
        view = env.step(policies[view.player_id].act(view)).observation
    raise AssertionError("excluded board did not reach a legal purchase")


def test_exact_buy_applies_draw_and_shares_dice_without_mutating_root():
    env, view = _live_buy_root()
    indices = candidate_indices(view)
    assert indices is not None
    assert view.legal_actions[indices[0]].kind == END
    buy = next(i for i in indices if view.legal_actions[i].kind == "BUY_DEVELOPMENT_CARD")
    deck = tuple(env.game.state.development_listdeck)
    outcomes = paired_outcomes(env, view, (indices[0], buy), 123)
    assert outcomes[0].draw is None
    assert outcomes[1].draw == deck[-1]
    assert outcomes[0].dice == outcomes[1].dice
    assert len(outcomes[0].dice) == 4
    assert all(outcome.completed_next_turn for outcome in outcomes)
    assert tuple(env.game.state.development_listdeck) == deck
    assert public_forecast_view(env.observe()) == view


def test_model_input_drops_beliefs_bank_and_absolute_seat_identity():
    env, view = _live_buy_root()
    inputs = model_inputs(view, candidate_indices(view))
    actor = (view.player_id + 1) % 4
    rotated = replace(
        env.observe(),
        player_id=actor,
        bank=(0, 0, 0, 0, 0),
        context=replace(view.context, actor=actor, turn_owner=actor),
        players=tuple(replace(p, player_id=(p.player_id + 1) % 4) for p in view.players),
        buildings=tuple(replace(b, owner=(b.owner + 1) % 4) for b in view.buildings),
        roads=tuple(replace(r, owner=(r.owner + 1) % 4) for r in view.roads),
    )
    np.testing.assert_array_equal(inputs, model_inputs(rotated, candidate_indices(rotated)))


def test_trade_nomination_keeps_exact_resource_identity_and_omits_unhelpful_trade():
    _, view = _live_buy_root()
    end = Action(END)
    useful = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 0, 1))
    useless = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 1, 0, 0, 0))
    root = replace(view, hand=(4, 0, 0, 2, 2), legal_actions=(useless, end, useful))
    assert candidate_indices(root) == (1, 2)
    assert root.legal_actions[candidate_indices(root)[1]] is useful
    assert candidate_indices(replace(root, legal_actions=(end, useless))) is None


def test_metrics_count_directional_ties_and_regret_instead_of_rewarding_end_always():
    report = rank_metrics((0.0, 0.5, -0.5), (0.0, 0.0, 0.25))
    assert report["selected"] == 2
    assert report["regret"] == pytest.approx(1.0)
    assert report["ordered_pairs"] == 3
    assert report["pair_credit"] == 0.5


def test_fixed_jobs_keep_whole_boards_disjoint():
    jobs = board_jobs()
    train = {board for role, board, _ in jobs if role == "train"}
    holdout = {board for role, board, _ in jobs if role == "holdout"}
    assert train == set(range(169030000, 169030012))
    assert holdout == set(range(169030100, 169030108))
    assert train.isdisjoint(holdout)
