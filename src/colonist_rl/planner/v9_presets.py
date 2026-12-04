"""Named V9 players that make a single directed domestic offer."""

from importlib import import_module

_POLICIES = {
    "v9-directed": ("v9", "V9Policy"),
    "v9-robber": ("v9_robber", "RobberPolicy"),
    "v9-neural-value": ("v9_neural_value", "NeuralValuePolicy"),
    "v9-robber-neural-value": ("v9_robber_neural_value", "RobberNeuralValuePolicy"),
}
V9_PRESETS = tuple(_POLICIES)


def v9_policy_type(name):
    module, class_name = _POLICIES[name]
    return getattr(import_module(f".{module}", __package__), class_name)
