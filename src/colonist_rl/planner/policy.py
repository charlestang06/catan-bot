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

    identity = "public-planner-v3"
    trade_identity = "protected-pricing-v1"

    def __init__(
        self, config: TurnPlannerConfig | None = None, *, unblock_before_roll: bool = True
    ):
        self._unblock_before_roll = unblock_before_roll
        self._economy = _PlannerEconomy(config)
        self._finisher = TurnWinPolicy(self._economy)

    def act(self, view: Observation) -> Action:
        winner = immediate_win_action(view)
        if winner is not None:
            return winner

        action = self._finisher.act(view)
        if not self._unblock_before_roll or view.context.has_rolled or action.kind != "ROLL":
            return action

        knight = next((a for a in view.legal_actions if a.kind == "PLAY_KNIGHT_CARD"), None)
        if knight is not None and view.board.tiles[view.robber_tile].number:
            vertices = view.board.tile_vertices[view.robber_tile]
            if any(b.owner == view.player_id and b.vertex in vertices for b in view.buildings):
                return knight
        return action

    def building_point_ceiling(self, view: Observation) -> BuildingPointCeiling | None:
        """Report the public building-point bound for this decision."""
        return building_point_ceiling(view)

    def building_point_ceiling(self, view: Observation) -> BuildingPointCeiling | None:
        """Report the public building-point bound for this decision."""
        return building_point_ceiling(view)

    def propose(self, view: Observation) -> TradeOffer | None:
        """Price a domestic offer while preserving a certified same-turn win."""
        from .priced_trade import protected_priced_trade_decision

        return protected_priced_trade_decision(view, finisher=self._finisher).offer
