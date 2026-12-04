"""Full-game research arms over the frozen V9 base."""

from collections import Counter

from .v9_discard_policy import DiscardValuePolicy
from .v10_strength_open import choose_strength_open
from .v10_tempo_spend import choose_spend


class GrowthPlanner(DiscardValuePolicy):
    opening = "growth"
    spend = False

    def __init__(self):
        super().__init__()
        self.identity += "+" + type(self).__name__
        self.research_changes = Counter()

    def act(self, view):
        baseline = super().act(view)
        ctx = view.context
        if self.opening and ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            move = choose_strength_open(view, baseline, self.opening)
            if move != baseline:
                self.research_changes["opening_replaced"] += 1
            return move
        if self.spend and ctx.kind == "PLAY_TURN" and ctx.has_rolled and not ctx.free_roads:
            if self._finisher.certified_action is baseline:
                return baseline
            move = choose_spend(view, baseline)
            if move != baseline and not self._safe(view):
                self.research_changes[f"spend_{baseline.kind}_to_{move.kind}"] += 1
                return move
        return baseline


class RecipePlanner(GrowthPlanner):
    opening = "recipe"


class EconomyPlanner(GrowthPlanner):
    opening = None
    spend = True


class GrowthEconomy(GrowthPlanner):
    spend = True


class RecipeEconomy(RecipePlanner):
    spend = True
