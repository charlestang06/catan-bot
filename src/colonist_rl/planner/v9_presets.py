"""Named V9 players and the directed decision policy inside each dynamic market."""

from importlib import import_module

_DIRECTED = {
    "v9-directed": ("v9", "V9Policy"),
    "v9-robber": ("v9_robber", "RobberPolicy"),
    "v9-neural-value": ("v9_neural_value", "NeuralValuePolicy"),
    "v9-robber-neural-value": ("v9_robber_neural_value", "RobberNeuralValuePolicy"),
}
_DISCARD = {
    "v9-discard-value": ("v9_discard_policy", "DiscardValuePolicy"),
    "v9-discard-search": ("v9_discard_policy", "DiscardSearchPolicy"),
}
CONTEST_PRESETS = {
    "v9-contested-site": ("v9_contests", "ContestedSitePolicy"),
    "v9-learned-contest": ("v9_contests", "LearnedContestPolicy"),
}
_V10_MOVES = {
    "v10": ("v10", "V10Policy"),
    "v10-race": ("v10", "RacePolicy"),
    "v10-race-solo": ("v10", "SoloRacePolicy"),
    "v10-opening": ("v10", "MarketOpeningPolicy"),
    "v10-opening-economy": ("v10", "EconomyOpeningPolicy"),
}
_STRENGTH_MOVES = {
    "v10-funded-opening": ("v10_funded_opening", "FundedOpeningPlanner"),
    "v10-finish-economy": ("v10_finish_economy", "FinishEconomyPlanner"),
    "v10-public-rollouts": ("v10_rollout_player", "RolloutPlayer"),
    "v10-stratified": ("v10_stratified_search", "StratifiedSearchPlanner"),
    "v10-rush": ("v10_rush_strategy", "RushPlanner"),
    "v10-city-first": ("v10_rush_strategy", "CityPlanner"),
    "v10-rush-draft": ("v10_rush_strategy", "RushDraft"),
    "v10-draft-and-rush": ("v10_rush_strategy", "DraftAndRush"),
    "v10-stratified-rush": ("v10_rush_strategy", "StratifiedRush"),
    "v10-table": ("v10_table_strategy", "TablePlanner"),
    "v10-frontier": ("v10_table_strategy", "FrontierPlanner"),
    "v10-table-frontier-army": ("v10_table_strategy", "TableFrontierArmy"),
    "v10-expert": ("v10_strategy", "ExpertPlanner"),
    "v10-army": ("v10_strategy", "ArmyPlanner"),
    "v10-recipe-army": ("v10_strategy", "RecipeArmy"),
    "v10-expert-army": ("v10_strategy", "ExpertArmy"),
    "v10-growth": ("v10_strength", "GrowthPlanner"),
    "v10-recipe": ("v10_strength", "RecipePlanner"),
    "v10-production": ("v10_strength", "EconomyPlanner"),
    "v10-growth-production": ("v10_strength", "GrowthEconomy"),
    "v10-recipe-production": ("v10_strength", "RecipeEconomy"),
}
_STRENGTH_MARKETS = {
    "v10-funded-market": "v10-funded-opening",
    "v10-rebid": "v9-discard-value",
    "v10-fast-seller": "v9-discard-value",
    "v10-stratified-market": "v10-stratified",
    "v10-stratified-seller-market": "v10-stratified",
    "v10-fast-market": "v9-discard-value",
    "v10-fast-finish": "v10-finish-economy",
    "v10-fast-rollouts": "v10-public-rollouts",
    "v10-fast-table-army": "v10-table-frontier-army",
    "v10-portfolio-market": "v9-discard-value",
    "v10-ladder-market": "v9-discard-value",
    "v10-ladder-stratified-seller": "v10-stratified",
    "v10-competitive-seller": "v9-discard-value",
    "v10-rush-seller": "v10-stratified-rush",
    "v10-adaptive-market": "v9-discard-value",
    "v10-table-adaptive": "v10-table",
    "v10-table-frontier-army-adaptive": "v10-table-frontier-army",
    "v10-next-seller": "v9-discard-value",
    "v10-recipe-army-tempo": "v10-recipe-army",
    "v10-recipe-army-seller": "v10-recipe-army",
    "v10-army-seller": "v10-army",
    "v10-liquid-seller": "v9-discard-value",
    "v10-pressure": "v9-discard-value",
    "v10-tempo": "v9-discard-value",
    "v10-surplus": "v9-discard-value",
    "v10-reserved": "v9-discard-value",
    "v10-recipe-reserved": "v10-recipe",
    "v10-early-reserved": "v10-recipe-production",
    "v10-growth-reserved": "v10-growth",
    "v10-army-reserved": "v10-army",
    "v10-growth-all": "v10-growth-production",
    "v10-recipe-all": "v10-recipe-production",
    "v10-production-tempo": "v10-production",
}
_POLICIES = {**_STRENGTH_MOVES, **_DIRECTED, **_DISCARD, **CONTEST_PRESETS, **_V10_MOVES}
HUMAN_PROXY = "human-tournament-v2"
V9_PRESETS = tuple(_DIRECTED)
V9_DEFAULT_BASE = "v9-discard-value"
DYNAMIC_V9_BASES = {
    "v9": V9_DEFAULT_BASE,
    "v9-dynamic-control": "v9-directed",
    "v9-direct-price": "v9-directed",
    "v9-negotiated": "v9-directed",
    "v9-discard-heuristic": "v9-robber-neural-value",
    **{name: name for name in _DISCARD},
    **{name: name for name in CONTEST_PRESETS},
    **{name: name for name in _V10_MOVES},
    **{name: name for name in _STRENGTH_MOVES},
    **_STRENGTH_MARKETS,
    "v10-trade": V9_DEFAULT_BASE,
    "v10-trade-cheap": V9_DEFAULT_BASE,
}
V9_PLAYERS = (*DYNAMIC_V9_BASES, *V9_PRESETS)


def v9_policy_type(name):
    module, class_name = _POLICIES[name]
    return getattr(import_module(f".{module}", __package__), class_name)


def v9_market_type(name):
    """Return the outgoing offer policy for a named dynamic player."""
    if name not in DYNAMIC_V9_BASES:
        raise ValueError(f"unknown dynamic V9 preset {name!r}")
    if name == "v10-rebid":
        from ..v10_rebid_market import RebidMarket

        return RebidMarket
    if name in {"v10-fast-seller", "v10-stratified-seller-market"}:
        from ..v10_market_strategy import CompetitiveAdaptiveMarket

        return CompetitiveAdaptiveMarket
    if name in {"v10-funded-market", "v10-stratified-market", "v10-fast-market", "v10-fast-finish", "v10-fast-rollouts", "v10-fast-table-army"}:
        from ..v10_fast_market import FastAdaptiveMarket

        return FastAdaptiveMarket
    if name == "v10-portfolio-market":
        from ..v10_portfolio_market import PortfolioMarket

        return PortfolioMarket
    if name == "v10-ladder-stratified-seller":
        from ..v10_market_strategy import CompetitiveLadderMarket

        return CompetitiveLadderMarket
    if name == "v10-ladder-market":
        from ..v10_exchange_ladder import ExchangeLadder

        return ExchangeLadder
    if name in {"v10-competitive-seller", "v10-rush-seller"}:
        from ..v10_competing_sellers import CompetitiveSeller

        return CompetitiveSeller
    if name in {"v10-adaptive-market", "v10-table-adaptive", "v10-table-frontier-army-adaptive"}:
        from ..v10_adaptive_market import AdaptiveMarketPolicy

        return AdaptiveMarketPolicy
    if name in {"v10-next-seller", "v10-liquid-seller", "v10-recipe-army-seller", "v10-army-seller"}:
        from ..v10_trade_responses import LiquidSeller, ReturnSeller

        return LiquidSeller if name == "v10-liquid-seller" else ReturnSeller
    if name == "v10-pressure":
        from .v10_pressure import PressureMarketPolicy

        return PressureMarketPolicy
    if name in {"v10-tempo", "v10-growth-all", "v10-recipe-all", "v10-production-tempo", "v10-recipe-army-tempo"}:
        from ..v10_tempo_trade import TempoTradePolicy

        return TempoTradePolicy
    if name in {"v10-surplus", "v10-reserved", "v10-recipe-reserved", "v10-early-reserved", "v10-growth-reserved", "v10-army-reserved"}:
        from ..v10_surplus_market import ReservedSeller, SurplusMarket

        return SurplusMarket if name == "v10-surplus" else ReservedSeller
    if name in {"v10", "v10-trade"}:
        from ..v10_trade import V10TradePolicy

        return V10TradePolicy
    if name in {"v9-negotiated", "v10-trade-cheap"}:
        from ..negotiated_pricing import NegotiatedPricePolicy

        return NegotiatedPricePolicy
    from ..dynamic_trade_policy import DynamicTradePolicy

    return DynamicTradePolicy
