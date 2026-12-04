"""Named V9 players and the directed decision policy inside each dynamic market."""

from importlib import import_module

_POLICIES = {
    "v9-directed": ("v9", "V9Policy"),
    "v9-robber": ("v9_robber", "RobberPolicy"),
    "v9-neural-value": ("v9_neural_value", "NeuralValuePolicy"),
    "v9-robber-neural-value": ("v9_robber_neural_value", "RobberNeuralValuePolicy"),
}
V9_PRESETS = tuple(_POLICIES)
V9_DEFAULT_BASE = "v9-robber-neural-value"
DYNAMIC_V9_BASES = {
    "v9": V9_DEFAULT_BASE,
    "v9-dynamic-control": "v9-directed",
    "v9-direct-price": "v9-directed",
    "v9-negotiated": "v9-directed",
}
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
