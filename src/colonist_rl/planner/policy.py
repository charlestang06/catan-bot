"""Full-game policy composed from public Catan planning strategies."""

from __future__ import annotations

from ..contracts import Action, Observation, TradeOffer
from .bank_settlement import MODES, BankSettlement
from .building_ceiling import BuildingPointCeiling, building_point_ceiling
from .draft_opening import EarlyCitySaving, draft_placement
from .funding import FundingPolicy
from .immediate_turn_win import immediate_win_action
from .monopoly_policy import choose_monopoly
from .multi_plan_policy import recipe_placement
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlannerConfig
from .robber_policy import select_robber_move
from .turn_win_search import TurnWinPolicy


class _PlannerEconomy:
    def __init__(self, config: TurnPlannerConfig | None, *, draft_opening: bool):
        self.raw = PublicTurnPlannerPolicy() if config is None else PublicTurnPlannerPolicy(config)
        self._placement = draft_placement if draft_opening else recipe_placement

    def _ordinary(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        return self._placement(view, self.raw.act(view))

    def act(self, view: Observation) -> Action:
        return choose_monopoly(view, self._ordinary(view), self._ordinary)


class PlannerPolicy:
    """Combine the snake draft, scoring-route funding, and certain finishes.

    Use one instance per player per game. Set funding=False for v5,
    draft_opening=False for v4, or selective_robber=False for the v3 preset.
    """

    identity = "public-planner-v6"
    trade_identity = "protected-pricing-v1"

    def __init__(
        self,
        config: TurnPlannerConfig | None = None,
        *,
        unblock_before_roll: bool = True,
        selective_robber: bool = True,
        draft_opening: bool | None = None,
        funding: bool | None = None,
        bank_settlement: str = "off",
    ):
        self._unblock_before_roll = unblock_before_roll
        self._selective_robber = selective_robber
        if draft_opening is None:
            draft_opening = selective_robber
        if funding is None:
            funding = draft_opening and selective_robber
        if not draft_opening:
            self.identity = "public-planner-v4" if selective_robber else "public-planner-v3"
        elif not selective_robber:
            self.identity = "public-planner-v3+draft-save"
        elif not funding:
            self.identity = "public-planner-v5"
        if funding and self.identity != "public-planner-v6":
            self.identity += "+funding"
        if bank_settlement not in MODES:
            raise ValueError(f"unknown bank settlement mode: {bank_settlement}")
        self._bank_settlement = None
        if bank_settlement != "off":
            self._bank_settlement = BankSettlement(bank_settlement)
            self.identity += f"+bank-settlement-{bank_settlement}"
        self._city_saving = EarlyCitySaving() if draft_opening else None
        self._economy = _PlannerEconomy(config, draft_opening=draft_opening)
        if funding:
            self._economy = FundingPolicy(self._economy)
        self._finisher = TurnWinPolicy(self._economy)

    def act(self, view: Observation) -> Action:
        winner = immediate_win_action(view)
        if winner is not None:
            return winner

        if self._bank_settlement is None:
            action = self._finisher.act(view)
        else:
            decision = self._finisher.decide(view)
            if decision.route:
                return decision.action
            action = decision.action
        if self._city_saving is not None:
            action = self._city_saving.choose(view, action)
        if self._bank_settlement is not None:
            action = self._bank_settlement.choose(view, action)
        if self._selective_robber and action.kind == "MOVE_ROBBER":
            return select_robber_move(view, action)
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

    def propose(self, view: Observation) -> TradeOffer | None:
        """Price a domestic offer while preserving a certified same-turn win."""
        from .priced_trade import protected_priced_trade_decision

        return protected_priced_trade_decision(view, finisher=self._finisher).offer
