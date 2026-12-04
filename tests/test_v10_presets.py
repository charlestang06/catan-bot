import pytest

from colonist_rl.adapters.jsettlers import _Session
from colonist_rl.adapters.jsettlers_market import DesktopMarketPolicy
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.negotiated_pricing import NegotiatedPricePolicy
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v9_presets import v9_market_type
from colonist_rl.planner.v10 import V10Policy
from colonist_rl.v10_trade import ForecastV10TradePolicy, MarginalV10TradePolicy, V10TradePolicy


@pytest.mark.parametrize("selector, opening, race, rival, market", [
    ("v10", "market", True, True, MarginalV10TradePolicy),
    ("v10-hand-forecast", "market", True, True, MarginalV10TradePolicy),
    ("v10-joint-hand-forecast", "market", True, True, ForecastV10TradePolicy),
    ("v10-stock-hands", "market", True, True, V10TradePolicy),
    ("v10-race", None, True, True, DynamicTradePolicy),
    ("v10-race-solo", None, True, False, DynamicTradePolicy),
    ("v10-opening", "market", False, True, DynamicTradePolicy),
    ("v10-opening-economy", "economy", False, True, DynamicTradePolicy),
    ("v10-trade", None, False, False, V10TradePolicy),
    ("v10-trade-cheap", None, False, False, NegotiatedPricePolicy),
    ("v9-discard-value", None, False, False, DynamicTradePolicy),
])
def test_presets_share_v9_base_and_isolate_mechanisms(selector, opening, race, rival, market):
    player = dynamic_v9_player(selector)
    assert type(player) is market
    assert isinstance(player.stock, DiscardValuePolicy)
    assert not player.stock.search_finalists
    assert getattr(player.stock, "opening_mode", None) == opening
    assert getattr(player.stock, "race", False) is race
    assert getattr(player.stock, "model_rivals", False) is rival


def test_native_worker_uses_same_combined_policy():
    session = _Session("v10")
    desktop = DesktopMarketPolicy(session, v9_market_type("v10"))
    simulator = dynamic_v9_player("v10")
    assert type(desktop.market.stock) is type(simulator.stock) is V10Policy
    assert type(desktop.market) is type(simulator)
    assert desktop.identity == simulator.stock.identity + "+" + simulator.trade_identity
