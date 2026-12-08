from catan_bot.dynamic_play import dynamic_v9_player
from catan_bot.planner.v9_discard_policy import DiscardValuePolicy
from catan_bot.planner.v9_presets import HAND_FORECAST_PRESETS
from catan_bot.planner.v10 import V10Policy
from catan_bot.v9_research import validate
from catan_bot.v10_market import ExchangeLadder, ForecastExchangeLadder
from catan_bot.v10_trade import MarginalV10TradePolicy


def test_shared_runner_keeps_the_four_price_ladder_study_arms_distinct():
    forecasts = {
        "v10-hand-forecast": (MarginalV10TradePolicy, V10Policy),
        "v10-ladder-forecast": (ForecastExchangeLadder, DiscardValuePolicy),
    }
    for name, (market, stock) in forecasts.items():
        player = dynamic_v9_player(name)
        assert type(player) is market
        assert type(player.stock) is stock
        assert name in HAND_FORECAST_PRESETS

    ladder = dynamic_v9_player("v10-ladder")
    assert type(ladder) is ExchangeLadder
    assert type(ladder.stock) is DiscardValuePolicy
    assert "v10-ladder" not in HAND_FORECAST_PRESETS
    validate({
        "version": 1, "role": "development", "hypothesis": "Matched field comparison",
        "boards": [5],
        "arms": {"reference": "v9-discard-value", "forecast": "v10-hand-forecast",
                 "ladder": "v10-ladder", "combined": "v10-ladder-forecast"},
        "reference": "reference", "opponent_lineup": ["v9-discard-value"] * 3,
        "max_game_steps": 4000,
    })
