"""Test early card purchases and the income needed to support them."""

from collections import Counter

from .v9_discard_policy import DiscardValuePolicy
from .v10_rush_draft import choose_rush_draft
from .v10_rush_spend import choose_rush_spend
from .v10_stratified_search import SCENARIOS
from .v9_search import search_values


class RushPlanner(DiscardValuePolicy):
    opening = False
    spend = "rush"
    stratified = False

    def __init__(self):
        super().__init__()
        self.identity += "+" + type(self).__name__
        self.research_changes = Counter()

    def _purchase_values(self, view):
        if self.stratified:
            return search_values(view, scenarios=SCENARIOS)
        return super()._purchase_values(view)

    def act(self, view):
        move = super().act(view)
        ctx = view.context
        if self.opening and ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            if getattr(self._grant_opening, "_last", None) == (view, move):
                return move
            candidate = choose_rush_draft(view, move)
        elif self.spend and ctx.kind == "PLAY_TURN" and not ctx.free_roads:
            if self._finisher.certified_action is move or getattr(self._economy, "committed_action", None) is move:
                return move
            candidate = choose_rush_spend(view, move, mode=self.spend)
            if candidate != move and ctx.has_rolled and self._safe(view):
                return move
        else:
            return move
        if candidate != move:
            self.research_changes[f"{ctx.kind}_{move.kind}_to_{candidate.kind}"] += 1
        return candidate


class CityPlanner(RushPlanner):
    spend = "city"


class RushDraft(RushPlanner):
    opening = True
    spend = None


class DraftAndRush(RushPlanner):
    opening = True


class StratifiedRush(DraftAndRush):
    stratified = True
