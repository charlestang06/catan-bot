import pytest

from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_table_strategy import FrontierPlanner, TableFrontierArmy, TablePlanner
from colonist_rl.v10_adaptive_market import AdaptiveMarketPolicy


@pytest.mark.parametrize("name, stock, market", [
    ("v10-table", TablePlanner, DynamicTradePolicy),
    ("v10-frontier", FrontierPlanner, DynamicTradePolicy),
    ("v10-adaptive-market", DiscardValuePolicy, AdaptiveMarketPolicy),
    ("v10-table-adaptive", TablePlanner, AdaptiveMarketPolicy),
    ("v10-table-frontier-army", TableFrontierArmy, DynamicTradePolicy),
    ("v10-table-frontier-army-adaptive", TableFrontierArmy, AdaptiveMarketPolicy),
])
def test_independent_planners_and_markets(name, stock, market):
    policy = dynamic_v9_player(name)
    assert type(policy) is market
    assert type(policy.stock) is stock
