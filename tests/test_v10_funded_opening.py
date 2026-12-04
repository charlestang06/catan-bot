from dataclasses import replace

import numpy as np
import torch

from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v9_draft import _geometry, _neural
from colonist_rl.planner.v10_funded_opening import (
    _EXPANSION,
    FundedOpeningPlanner,
    _draft,
    _fallback,
    _first_road_menu,
    _funded,
    _new_port_opens_build,
    _pay_expansion,
    choose_funded_opening,
)
from colonist_rl.simulator import corrected_game
from colonist_rl.v9_research import validate
from colonist_rl.v10_fast_market import FastAdaptiveMarket


def test_public_first_road_menu_matches_whole_observation_and_pinned_choice():
    game = corrected_game()
    view = game.reset(1670314246)
    stock = DiscardValuePolicy()
    for _ in range(3):
        settlement = stock.act(view)
        hypothetical = _first_road_menu(view, settlement.target)
        live = game.step(settlement).observation
        assert hypothetical == live
        road = stock.act(live)
        assert DiscardValuePolicy().act(hypothetical) == road
        view = game.step(road).observation


def test_draft_keeps_only_vacant_third_sites_and_zeroes_blocked_exits():
    game = corrected_game()
    view = game.reset(1670314246)
    for _ in range(4):
        view = game.step(view.legal_actions[0]).observation
    allowed = np.zeros(len(view.board.vertices), dtype=bool)
    allowed[[a.target for a in view.legal_actions]] = True
    sites = [a.target for a in view.legal_actions[:3]]
    seconds, free = _draft(view, sites, allowed)
    exclude = _geometry(view.board)[4]
    for site, returns, vacancy in zip(sites, seconds, free, strict=True):
        assert allowed[returns].all()
        assert not exclude[site, returns].any()
        assert not vacancy[:, exclude[site]].any()
        assert not (vacancy & exclude[returns]).any()
        assert not vacancy[:, ~allowed].any()
        assert _fallback(view, site, returns, np.zeros_like(vacancy)) == 0


def test_funding_prices_an_additional_road_and_uses_only_whole_exchanges():
    hands = np.array([[1, 1, 1, 1, 0], [2, 2, 1, 1, 0], [2, 1, 1, 1, 2], [2, 1, 1, 1, 1]])
    assert _funded(hands, _EXPANSION, np.array([4, 4, 4, 4, 2])).tolist() == [
        False,
        True,
        True,
        False,
    ]
    assert not _funded(hands[2], _EXPANSION, np.full(5, 4))


def test_picks_original_neural_finalist_only_and_passes_other_prompts_through():
    game = corrected_game()
    view = game.reset(1923631276)
    stock = DiscardValuePolicy()
    for step in range(16):
        incumbent = stock.act(view)
        choice = choose_funded_opening(view, incumbent)
        if step in (0, 2, 4):
            with torch.inference_mode():
                logits = _neural()(view).logits.numpy()
            shortlisted = np.argsort(-logits, kind="stable")[:4]
            assert any(choice is view.legal_actions[index] for index in shortlisted)
            assert choose_funded_opening(view, incumbent) is choice
            assert (
                choose_funded_opening(replace(view, legal_actions=(incumbent,)), incumbent)
                is incumbent
            )
        else:
            assert choice is incumbent
        view = game.step(incumbent).observation


def test_port_bonus_requires_a_newly_fundable_followup_after_paying_for_the_site():
    old = np.full(5, 4)
    port = np.array([2, 4, 4, 4, 4])
    funded, remainder = _pay_expansion(np.array([[4, 1, 1, 1, 0], [3, 1, 1, 1, 0]]), port)
    assert funded.tolist() == [True, False]
    assert remainder[0].tolist() == [0, 0, 0, 0, 0]
    hands = np.array([[2, 0, 1, 1, 0], [0, 0, 1, 1, 1], [4, 0, 1, 1, 0]])
    assert _new_port_opens_build(hands, old, port).tolist() == [True, False, False]


def test_shared_runner_presets_select_funded_moves_and_independent_markets():
    manifest = {
        "version": 1,
        "role": "development",
        "hypothesis": "Test the funded third-site opening on its own and with adaptive trade",
        "boards": [1670314246],
        "arms": {
            "reference": "v9-discard-value",
            "funded": "v10-funded-opening",
            "both": "v10-funded-market",
        },
        "reference": "reference",
        "opponent_lineup": ["v9-discard-value"] * 3,
        "max_game_steps": 4000,
    }
    assert validate(manifest) is manifest
    policies = [dynamic_v9_player(name) for name in manifest["arms"].values()]
    ref, funded, combined = policies
    assert type(ref) is type(funded) is DynamicTradePolicy
    assert type(ref.stock) is DiscardValuePolicy
    assert type(combined) is FastAdaptiveMarket
    assert type(funded.stock) is type(combined.stock) is FundedOpeningPlanner
    game = corrected_game()
    view = game.reset(manifest["boards"][0])
    # Genuine development menu where the payable first-road destination changes the pick.
    incumbent = ref.stock.act(view)
    opening = funded.stock.act(view)
    assert combined.stock.act(view) == opening != incumbent
    assert funded.stock.research_changes == combined.stock.research_changes == {"funded_opening": 1}
    road = game.step(opening).observation
    assert funded.stock.act(road) == combined.stock.act(road) == ref.stock.act(road)
