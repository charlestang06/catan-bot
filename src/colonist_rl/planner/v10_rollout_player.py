"""Protect V9's winning routes when choosing a purchase through native continuations."""

from collections import Counter

from .v9_discard_policy import DiscardValuePolicy
from .v10_rollout_planner import RolloutChooser


class RolloutPlayer(DiscardValuePolicy):
    def __init__(self):
        super().__init__()
        self.identity += "+public-native-rollouts"
        self.rollout = RolloutChooser()
        self.research_changes = Counter()

    def act(self, view):
        incumbent = super().act(view)
        if incumbent.kind not in {"BUILD_CITY", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"}:
            return incumbent
        if (view.context.kind != "PLAY_TURN" or not view.context.has_rolled or
                view.context.free_roads or self._finisher.certified_action is incumbent):
            return incumbent
        if (getattr(self._economy, "committed_action", None) is incumbent and
                getattr(self._economy, "_remaining", ())):
            return incumbent
        if self._safe(view):
            return incumbent
        move = self.rollout.choose(view, incumbent)
        if move != incumbent:
            self.research_changes[f"rollout_{incumbent.kind}_to_{move.kind}"] += 1
        return move
