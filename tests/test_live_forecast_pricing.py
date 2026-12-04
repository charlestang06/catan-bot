from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pytest
from test_dynamic_trade_policy import EMPTY, ORE, WOOD, city_position

from colonist_rl import dynamic_play, dynamic_trade_policy, v10_trade
from colonist_rl.contracts import HandPosterior, ResourceBelief
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_player, play_market_game
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy, _best_quote, _Price, _public_hands
from colonist_rl.v10_trade import _joint_round, _Offer


def _uncertain_sellers():
    view = city_position(((2, 0, 0, 2, 2), ORE, ORE, EMPTY))
    return replace(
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


@pytest.mark.parametrize(
    ("name", "incumbent"),
    [
        ("v9-hand-forecast", "v9"),
        ("v10", "v10-stock-hands"),
        ("v10-hand-forecast", "v10-stock-hands"),
        ("v10-joint-hand-forecast", "v10-stock-hands"),
    ],
)
def test_live_pricing_selects_the_likely_supplier_and_falls_back_on_legacy_views(name, incumbent):
    view = _uncertain_sellers()
    states = ((view.hand, ORE, WOOD, EMPTY), (view.hand, WOOD, ORE, EMPTY))
    history = TurnHistory(remaining=2)
    forecast = dynamic_v9_player(name)
    stock = dynamic_v9_player(incumbent)
    legacy_quote = stock.propose_quote(view, history)
    assert legacy_quote == forecast.propose_quote(view, history)
    for weights, seller in [((0.99, 0.01), 1), ((0.01, 0.99), 2)]:
        public = replace(view, hand_posterior=HandPosterior((0, 1, 2, 3), states, weights))
        gate = DynamicTradePolicy.propose_quote(forecast, public, history)
        assert gate.audience == (seller,)
        assert forecast.propose_quote(public, history) == QuoteRequest((seller,), WOOD, ORE)
        assert stock.propose_quote(public, history) == legacy_quote


def test_v10_scores_identical_marginals_like_stock_in_gate_and_sequence(monkeypatch):
    view = _uncertain_sellers()
    for seat in (1, 2):
        assert set(map(tuple, _public_hands(view, seat))) == {ORE, WOOD}
    history = TurnHistory(
        remaining=2,
        declined=frozenset({(1, WOOD, ORE)}),
    )
    stock = dynamic_v9_player("v10-stock-hands")
    default = dynamic_v9_player("v10")
    gates, searches = [], []
    scalar_search = v10_trade._choose_sequence

    def record_gate(prices, partners, odds, utility):
        gates.append((odds.copy(), utility.copy()))
        return _best_quote(prices, partners, odds, utility)

    def record_search(options, remaining, refusals, weights):
        assert weights is None and all(option.world_odds is None for option in options)
        assert refusals
        searches.append((options, refusals))
        return scalar_search(options, remaining, refusals)

    monkeypatch.setattr(dynamic_trade_policy, "_best_quote", record_gate)
    monkeypatch.setattr(v10_trade, "_choose_sequence", record_search)
    expected = stock.propose_quote(view, history)
    assert expected == QuoteRequest((2,), WOOD, ORE)
    for second in ((ORE, WOOD), (WOOD, ORE)):
        states = ((view.hand, ORE, second[0], EMPTY), (view.hand, WOOD, second[1], EMPTY))
        posterior = HandPosterior((0, 1, 2, 3), states, (0.5, 0.5))
        assert default.propose_quote(replace(view, hand_posterior=posterior), history) == expected
    assert len(gates) == len(searches) == 3
    for gate in gates[1:]:
        np.testing.assert_array_equal(gate, gates[0])
    assert searches[0] == searches[1] == searches[2]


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


def test_historical_market_runner_pins_its_original_v10_selector():
    with patch.object(dynamic_play, "_player", wraps=dynamic_play._player) as factory:
        play_market_game(10, roster=("stock", "v10", "stock", "stock"), max_steps=1)
    assert [call.args[0] for call in factory.call_args_list] == [
        "stock",
        "v10-stock-hands",
        "stock",
        "stock",
    ]
