"""Production-runner challengers for the public draft and road decisions."""

from .v10_frontier import choose_frontier
from .v10_strategy import ExpertPlanner
from .v10_table_draft import choose_table_draft


class TablePlanner(ExpertPlanner):
    opening = None
    table = True
    frontier = False

    def act(self, view):
        incumbent = super().act(view)
        ctx = view.context
        if ctx.kind.startswith("BUILD_INITIAL_") and getattr(
            self._grant_opening, "_last", None
        ) == (view, incumbent):
            return incumbent
        if self.table and ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            move = choose_table_draft(view, incumbent)
            if move != incumbent:
                self.research_changes["table_draft"] += 1
            return move
        if self.frontier and incumbent.kind == "BUILD_ROAD":
            paid = ctx.kind == "PLAY_TURN" and ctx.has_rolled and not ctx.free_roads
            if not paid and ctx.kind != "BUILD_INITIAL_ROAD":
                return incumbent
            if paid and (
                self._finisher.certified_action is incumbent
                or getattr(self._economy, "committed_action", None) is not None
                or self._safe(view)
            ):
                return incumbent
            move = choose_frontier(view, incumbent)
            if move != incumbent:
                self.research_changes["paid_road" if paid else "opening_road"] += 1
                if self.destination_plan is not None:
                    # V9's route may start on an edge that was never built.
                    self.destination_plan = type(self.destination_plan)()
                self._last_setup = None if paid else (view, move)
            return move
        return incumbent


class FrontierPlanner(TablePlanner):
    table = False
    frontier = True


class TableFrontierArmy(TablePlanner):
    frontier = True
    army = True
