"""A bounded neural correction to V9's economic winner estimate."""

from functools import lru_cache
from importlib.resources import files

import numpy as np

from .v9 import V9Policy
from .v9_learned import COLUMNS, Inventory, LocalEconomy, inventory_features, model


@lru_cache(maxsize=1)
def weights():
    path = files(__package__).joinpath("v9_neural_value_weights.npz")
    with path.open("rb") as stream, np.load(stream, allow_pickle=False) as data:
        if tuple(data["columns"]) != COLUMNS:
            raise ValueError("neural value model expects a different feature order")
        return tuple(
            data[name].astype(float) for name in ("center", "scale", "hidden", "bias", "out")
        )


def score_features(design):
    center, scale, hidden, bias, out = weights()
    z = np.clip((design - center) / scale, -4, 4)
    correction = np.tanh(np.tanh(z @ hidden + bias) @ out)
    return design @ model() + correction


def inventory_values(state, hands):
    """Score alternative hands using the production neural economic evaluator."""
    return score_features(inventory_features(state, hands))


class NeuralInventory(Inventory):
    @staticmethod
    def score(design):
        return float(score_features(design))


class NeuralEconomy(LocalEconomy):
    inventory_type = NeuralInventory


class NeuralValuePolicy(V9Policy):
    economy_type = NeuralEconomy

    def __init__(self):
        super().__init__()
        self.identity = "v9-neural-economic-value"
