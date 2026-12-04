"""Named V9 players and the directed decision policy inside each dynamic market."""

from importlib import import_module

_POLICIES = {
    "v9-directed": ("v9", "V9Policy"),
    "v9-robber": ("v9_robber", "RobberPolicy"),
    "v9-neural-value": ("v9_neural_value", "NeuralValuePolicy"),
    "v9-robber-neural-value": ("v9_robber_neural_value", "RobberNeuralValuePolicy"),
    "v9-discard-value": ("v9_discard_policy", "DiscardValuePolicy"),
    "v9-discard-search": ("v9_discard_policy", "DiscardSearchPolicy"),
}
V9_DEFAULT_BASE = "v9-discard-value"
DYNAMIC_V9_BASES = {
    "v9": V9_DEFAULT_BASE,
    "v9-dynamic-control": "v9-directed",
    "v9-direct-price": "v9-directed",
    "v9-negotiated": "v9-directed",
    "v9-discard-heuristic": "v9-robber-neural-value",
    "v9-discard-value": "v9-discard-value",
    "v9-discard-search": "v9-discard-search",
}
# These selectors use directed offers. Each dynamic selector wraps its base in the market.
V9_PRESETS = tuple(name for name in _POLICIES if name not in DYNAMIC_V9_BASES)
V9_PLAYERS = (*DYNAMIC_V9_BASES, *V9_PRESETS)


def v9_policy_type(name):
    module, class_name = _POLICIES[name]
    return getattr(import_module(f".{module}", __package__), class_name)


def v9_market_type(name):
    """Return the outgoing offer policy for a named dynamic player."""
    if name not in DYNAMIC_V9_BASES:
        raise ValueError(f"unknown dynamic V9 preset {name!r}")
    if name == "v9-negotiated":
        from ..negotiated_pricing import NegotiatedPricePolicy

        return NegotiatedPricePolicy
    from ..dynamic_trade_policy import DynamicTradePolicy

    return DynamicTradePolicy
