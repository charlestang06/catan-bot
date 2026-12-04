from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.planner import v10_opening
from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.planner.v9_draft import NeuralDraftPolicy
from colonist_rl.simulator import corrected_game


def test_a_swap_must_complete_a_recipe_without_spending_bank_collateral_twice():
    ratios = np.full(5, 4)
    hands = np.array([[[1, 0, 1, 1, 0]]])
    chances = np.zeros((1, 1, 5, 5))
    chances[:, :, 0, 4] = 1
    assert v10_opening._purchase_access(hands, ratios) == 0
    assert v10_opening._purchase_access(hands, ratios, chances) == pytest.approx(1 / 3)
    assert v10_opening._purchase_access(hands, ratios, chances.swapaxes(-1, -2)) == 0
    assert v10_opening._purchase_access(np.array([[[4, 0, 1, 0, 0]]]), ratios, chances) == 0


def test_first_settlement_and_setup_roads_bypass_reranking(monkeypatch):
    def unexpected_inference():
        pytest.fail("only the second settlement should run the network")

    monkeypatch.setattr(v10_opening, "_neural", unexpected_inference)
    game = corrected_game()
    first = game.reset(17)
    pick = first.legal_actions[2]
    assert v10_opening.choose_opening_action(first, pick) is pick
    game.step(pick)
    road = game.observe()
    assert v10_opening.choose_opening_action(road, road.legal_actions[0]) is road.legal_actions[0]


def test_second_settlement_stays_in_neural_shortlist_and_requires_a_willing_partner():
    game = corrected_game()
    view = game.reset(17)
    while setup_stage(view) != 2:
        game.step(view.legal_actions[0])
        view = game.observe()
    incumbent = NeuralDraftPolicy.opening_choice(view, view.legal_actions[0])
    import torch

    with torch.inference_mode():
        ranked = v10_opening._neural()(view).logits.argsort(descending=True)[:3]
    shortlist = [view.legal_actions[i] for i in ranked]
    for mode in ("economy", "market"):
        assert v10_opening.choose_opening_action(view, incumbent, mode) in shortlist

    # A rival producing exclusively ore can sell ore for wood for an expansion, not vice versa.
    layout = board_production(view.board)
    income = np.zeros_like(layout.by_site_and_roll)
    rival = next(b for b in view.buildings if b.owner != view.player_id)
    income[rival.vertex, :, 4] = 1
    chances = v10_opening._trade_chances(
        replace(view, beliefs=()), replace(layout, by_site_and_roll=income)
    )
    assert np.allclose(chances[..., 0, 4], 1 / 3)
    assert not chances[..., 4, 0].any()
