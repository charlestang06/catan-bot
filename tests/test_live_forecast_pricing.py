from dataclasses import replace

import numpy as np
import pytest
from test_dynamic_trade_policy import EMPTY, ORE, WOOD, city_position

from colonist_rl.contracts import HandPosterior, ResourceBelief
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_player, play_market_game
from colonist_rl.dynamic_trade_policy import _best_quote, _Price
from colonist_rl.v10_trade import _joint_round, _Offer


@pytest.mark.parametrize("incumbent, forecast_selector", [
    ("v9", "v9-hand-forecast"), ("v10-pilot", "v10-hand-forecast"),
])
def test_live_pricing_selects_the_likely_supplier_and_falls_back_on_legacy_views(incumbent, forecast_selector):
    view = city_position(((2, 0, 0, 2, 2), ORE, ORE, EMPTY))
    view = replace(
        view,
        beliefs=tuple(
            ResourceBelief(
                b.player_id,
                (0.5, 0.0, 0.0, 0.0, 0.5),
                EMPTY,
                (1, 0, 0, 0, 1),
                (0.25, 0.0, 0.0, 0.0, 0.25),
            )
            if b.player_id in (1, 2)
            else b
            for b in view.beliefs
        ),
    )
    states = ((view.hand, ORE, WOOD, EMPTY), (view.hand, WOOD, ORE, EMPTY))
    history = TurnHistory(remaining=2)
    forecast = dynamic_v9_player(forecast_selector)
    stock = dynamic_v9_player(incumbent)
    legacy_quote = stock.propose_quote(view, history)
    assert legacy_quote == forecast.propose_quote(view, history)
    for weights, seller in [((0.99, 0.01), 1), ((0.01, 0.99), 2)]:
        public = replace(view, hand_posterior=HandPosterior((0, 1, 2, 3), states, weights))
        assert forecast.propose_quote(public, history) == QuoteRequest((seller,), WOOD, ORE)
        assert stock.propose_quote(public, history) == legacy_quote


def test_multi_recipient_scoring_distinguishes_duplicate_and_exclusive_suppliers():
    # Holdings alone make a seller willing in these two synthetic worlds.
    weights = np.array([0.5, 0.5])
    duplicate = np.array([[1.0, 0.0], [1.0, 0.0]])
    exclusive = np.array([[1.0, 0.0], [0.0, 1.0]])
    odds = np.array([[0.5], [0.5]])
    gain = np.ones_like(odds)
    price = _Price(WOOD, ORE, ())
    for state_rates, audience, union in [
        (duplicate, (1,), 0.5),
        (exclusive, (1, 2), 1.0),
    ]:
        request = _best_quote(
            [price], (1, 2), odds, gain, by_world=state_rates[:, None, :], weights=weights
        )
        assert request.audience == audience
        option = _Offer(request, (), (0, 1), (0.5, 0.5), (1.0, 1.0), (0.0, 0.0), state_rates)
        _, filled, _ = _joint_round(option, option.gains, np.zeros((2, 2)), weights)
        assert filled == pytest.approx(union)


def test_historical_market_runner_cannot_silently_use_legacy_hands_for_forecast_seat():
    with pytest.raises(ValueError, match="colonist_rl.v9_research"):
        play_market_game(10, roster=("stock", "v9-hand-forecast", "stock", "stock"))
