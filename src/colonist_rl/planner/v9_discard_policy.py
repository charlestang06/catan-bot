"""Production V9 playing policies with experimental retained-hand discard selection."""

from .v9_discard import DiscardPlanner
from .v9_robber_neural_value import RobberNeuralValuePolicy


class DiscardValuePolicy(RobberNeuralValuePolicy):
    search_finalists = False

    def __init__(self):
        super().__init__()
        self.discards = DiscardPlanner(search=self.search_finalists)
        self.identity += "+discard-search" if self.search_finalists else "+discard-value"

    def act(self, view):
        if (
            view.context.kind == "DISCARD"
            and view.context.discard_remaining > 0
            and view.legal_actions
            and all(action.kind == "DISCARD_RESOURCE" for action in view.legal_actions)
        ):
            return self.discards.act(view)
        return super().act(view)


class DiscardSearchPolicy(DiscardValuePolicy):
    search_finalists = True
