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
    "v10-pilot": ("v10", "V10Policy"),
    "v10-race": ("v10", "RacePolicy"),
    "v10-race-solo": ("v10", "SoloRacePolicy"),
    "v10-opening": ("v10", "MarketOpeningPolicy"),
    "v10-opening-economy": ("v10", "EconomyOpeningPolicy"),
}
_POLICIES = {**_DIRECTED, **_DISCARD, **CONTEST_PRESETS, **_V10_MOVES}
HUMAN_PROXY = "human-tournament-v2"
V9_PRESETS = tuple(_DIRECTED)
V9_DEFAULT_BASE = "v9-discard-value"
HAND_FORECAST_PRESETS = frozenset(
    {"v9-hand-forecast", "v10-hand-forecast", "v10-joint-hand-forecast", "v10-ladder-forecast"}
)
DYNAMIC_V9_BASES = {
    "v9-hand-forecast": V9_DEFAULT_BASE,
    "v10-hand-forecast": "v10-pilot",
    "v10-joint-hand-forecast": "v10-pilot",
    "v10-stock-hands": "v10-pilot",
    "v10-ladder": V9_DEFAULT_BASE,
    "v10-ladder-forecast": V9_DEFAULT_BASE,
    "v9": V9_DEFAULT_BASE,
    "v10": V9_DEFAULT_BASE,
    "v9-dynamic-control": "v9-directed",
    "v9-direct-price": "v9-directed",
    "v9-negotiated": "v9-directed",
    "v9-discard-heuristic": "v9-robber-neural-value",
    **{name: name for name in _DISCARD},
    **{name: name for name in CONTEST_PRESETS},
    **{name: name for name in _V10_MOVES},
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
    if name == "v9-hand-forecast":
        from ..dynamic_trade_policy import ForecastTradePolicy

        return ForecastTradePolicy
    if name == "v10-hand-forecast":
        from ..v10_trade import MarginalV10TradePolicy

        return MarginalV10TradePolicy
    if name == "v10-joint-hand-forecast":
        from ..v10_trade import ForecastV10TradePolicy

        return ForecastV10TradePolicy
    if name == "v10-ladder-forecast":
        from ..v10_market import ForecastExchangeLadder

        return ForecastExchangeLadder
    if name == "v10":
        from ..v10_market import OpponentLadder

        return OpponentLadder
    if name == "v10-ladder":
        from ..v10_market import ExchangeLadder

        return ExchangeLadder
    if name in {"v10-pilot", "v10-stock-hands", "v10-trade"}:
        from ..v10_trade import V10TradePolicy

        return V10TradePolicy
    if name in {"v9-negotiated", "v10-trade-cheap"}:
        from ..negotiated_pricing import NegotiatedPricePolicy

        return NegotiatedPricePolicy
    from ..dynamic_trade_policy import DynamicTradePolicy

    return DynamicTradePolicy
