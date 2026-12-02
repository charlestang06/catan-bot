"""Full-game policy composed from public Catan planning strategies."""

from __future__ import annotations

from ..contracts import Action, Observation, TradeOffer
from .building_ceiling import BuildingPointCeiling, building_point_ceiling
from .immediate_turn_win import immediate_win_action
from .monopoly_policy import choose_monopoly
from .multi_plan_policy import recipe_placement
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlannerConfig
from .turn_win_search import TurnWinPolicy


class _PlannerEconomy:
    def __init__(self, config: TurnPlannerConfig | None):
        self.raw = PublicTurnPlannerPolicy() if config is None else PublicTurnPlannerPolicy(config)

    def _ordinary(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        return recipe_placement(view, self.raw.act(view))

    def act(self, view: Observation) -> Action:
        return choose_monopoly(view, self._ordinary(view), self._ordinary)


class PlannerPolicy:
    """Combine recipe openings, certain finishes, and public economic planning.

    Use one instance per player per game. Only the winning-turn solver carries
    a plan between decisions, and each step is checked against the fresh menu.
    """

    identity = "public-planner-v2"

    def __init__(self, config: TurnPlannerConfig | None = None):
        self._economy = _PlannerEconomy(config)
        self._finisher = TurnWinPolicy(self._economy)

    def act(self, view: Observation) -> Action:
        winner = immediate_win_action(view)
        return winner if winner is not None else self._finisher.act(view)

    def building_point_ceiling(self, view: Observation) -> BuildingPointCeiling | None:
        """Report the public building-point bound for this decision."""
        return building_point_ceiling(view)

    def propose(self, view: Observation) -> TradeOffer | None:
        return self._economy.raw.propose(view)
