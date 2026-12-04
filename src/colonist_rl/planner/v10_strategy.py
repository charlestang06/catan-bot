"""Independent second-wave contenders. Each preserves pinned V9's certified finishes."""

from collections import Counter

from .v9_discard_policy import DiscardValuePolicy
from .v10_army_economy import choose_army_economy
from .v10_open_expert import choose_expert_open
from .v10_strength_open import choose_strength_open


class ExpertPlanner(DiscardValuePolicy):
    opening = "expert"
    army = False

    def __init__(self):
        super().__init__()
        self.identity += "+" + type(self).__name__
        self.research_changes = Counter()

    def act(self, view):
        incumbent = super().act(view)
        ctx = view.context
        if self.opening and ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            move = (
                choose_expert_open(view, incumbent)
                if self.opening == "expert"
                else choose_strength_open(view, incumbent, self.opening)
            )
            if move != incumbent:
                self.research_changes["expert_opening"] += 1
            return move
        if self.army and ctx.kind == "PLAY_TURN" and not ctx.free_roads:
            if self._finisher.certified_action is incumbent:
                return incumbent
            move = choose_army_economy(view, incumbent)
            if move != incumbent and (not ctx.has_rolled or not self._safe(view)):
                self.research_changes[f"army_{incumbent.kind}_to_{move.kind}"] += 1
                return move
        return incumbent


class ArmyPlanner(ExpertPlanner):
    opening = None
    army = True


class ExpertArmy(ExpertPlanner):
    army = True


class RecipeArmy(ExpertArmy):
    opening = "recipe"
