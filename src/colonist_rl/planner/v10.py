"""Compose the V10 opening and endgame interventions over pinned V9 decisions."""

from collections import Counter

from .v9_discard_policy import DiscardValuePolicy
from .v10_opening import choose_opening_action
from .v10_race import choose_race_action


class V10Policy(DiscardValuePolicy):
    opening_mode = "market"
    race = True
    model_rivals = True

    def __init__(self):
        super().__init__()
        self.research_changes = Counter()
        if self.opening_mode:
            self.identity += "+v10-opening-" + self.opening_mode
        if self.race:
            self.identity += "+v10-race" if self.model_rivals else "+v10-race-solo"

    def act(self, view):
        incumbent = super().act(view)
        ctx = view.context
        if self.opening_mode and ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            move = choose_opening_action(view, incumbent, self.opening_mode)
            if move != incumbent:
                self.research_changes["second_settlement_switched"] += 1
            return move
        if self.race and ctx.kind == "PLAY_TURN" and ctx.has_rolled and not ctx.free_roads:
            if self._finisher.certified_action is incumbent:
                return incumbent
            move = choose_race_action(view, incumbent, model_rivals=self.model_rivals)
            if move != incumbent and not self._safe(view):
                self.research_changes[f"race_{incumbent.kind}_to_{move.kind}"] += 1
                return move
        return incumbent


class RacePolicy(V10Policy):
    opening_mode = None


class SoloRacePolicy(RacePolicy):
    model_rivals = False


class MarketOpeningPolicy(V10Policy):
    race = False


class EconomyOpeningPolicy(MarketOpeningPolicy):
    opening_mode = "economy"
