import pytest

from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_finish_economy import FinishEconomyPlanner
from colonist_rl.planner.v10_rollout_player import RolloutPlayer
from colonist_rl.v10_exchange_ladder import ExchangeLadder
from colonist_rl.v10_fast_market import FastAdaptiveMarket
from colonist_rl.v10_market_strategy import CompetitiveAdaptiveMarket, CompetitiveLadderMarket
from colonist_rl.planner.v10_stratified_search import StratifiedSearchPlanner
from colonist_rl.v10_portfolio_market import PortfolioMarket


@pytest.mark.parametrize("name, market, stock", [
    ("v10-fast-seller", CompetitiveAdaptiveMarket, DiscardValuePolicy),
    ("v10-stratified-market", FastAdaptiveMarket, StratifiedSearchPlanner),
    ("v10-stratified-seller-market", CompetitiveAdaptiveMarket, StratifiedSearchPlanner),
    ("v10-fast-market", FastAdaptiveMarket, DiscardValuePolicy),
    ("v10-fast-finish", FastAdaptiveMarket, FinishEconomyPlanner),
    ("v10-fast-rollouts", FastAdaptiveMarket, RolloutPlayer),
    ("v10-portfolio-market", PortfolioMarket, DiscardValuePolicy),
    ("v10-ladder-market", ExchangeLadder, DiscardValuePolicy),
    ("v10-ladder-stratified-seller", CompetitiveLadderMarket, StratifiedSearchPlanner),
    ("v10-finish-economy", DynamicTradePolicy, FinishEconomyPlanner),
    ("v10-public-rollouts", DynamicTradePolicy, RolloutPlayer),
])
def test_run_economic_policy(name, market, stock):
    policy = dynamic_v9_player(name)
    assert type(policy) is market
    assert type(policy.stock) is stock
