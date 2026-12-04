from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v9_presets import HAND_FORECAST_PRESETS
from colonist_rl.planner.v10 import V10Policy
from colonist_rl.v9_research import validate
from colonist_rl.v10_market import ExchangeLadder
from colonist_rl.v10_trade import MarginalV10TradePolicy


def test_shared_runner_preserves_the_two_forecast_selectors_and_separate_qualified_ladder():
    for name in ("v10", "v10-hand-forecast"):
        pilot = dynamic_v9_player(name)
        assert type(pilot) is MarginalV10TradePolicy
        assert type(pilot.stock) is V10Policy
        assert name in HAND_FORECAST_PRESETS
    ladder = dynamic_v9_player("v10-ladder")
    assert type(ladder) is ExchangeLadder
    assert type(ladder.stock) is DiscardValuePolicy
    assert "v10-ladder" not in HAND_FORECAST_PRESETS
    validate({
        "version": 1, "role": "development", "hypothesis": "Matched field comparison",
        "boards": [5], "arms": {"reference": "v9-discard-value", "forecast": "v10",
                                "ladder": "v10-ladder"}, "reference": "reference",
        "opponent_lineup": ["v9-discard-value"] * 3, "max_game_steps": 4000,
    })
