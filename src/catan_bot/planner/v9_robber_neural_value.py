"""Combine the independently evaluated directed V9 robber and economic policies."""

from .v9_neural_value import NeuralValuePolicy
from .v9_robber import RobberMixin

MODEL_IDENTITY = "v9-neural-economic-value+robber-forecast"


class RobberNeuralValuePolicy(RobberMixin, NeuralValuePolicy):
    """Keep the robber's linear forecast and use neural values for purchases and trade replies."""

    def __init__(self):
        super().__init__()
        self.identity = MODEL_IDENTITY
