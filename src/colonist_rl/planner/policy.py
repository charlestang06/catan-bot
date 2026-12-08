"""Full-game policy composed from public Catan planning strategies."""

from __future__ import annotations

from dataclasses import asdict, replace
from functools import partial

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation, TradeOffer
from .bank_settlement import MODES, BankSettlement
from .building_ceiling import BuildingPointCeiling, building_point_ceiling
from .destination_followthrough import DestinationFollowThrough
from .draft_opening import EarlyCitySaving, draft_placement
from .exact_trade import eligible_trade_partners, meets_trade_requirements
from .funding import FundingPolicy
from .immediate_turn_win import immediate_win_action
from .monopoly_policy import choose_monopoly
from .multi_plan_policy import recipe_placement
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlannerConfig, _context_supported
from .road_building_finish import find_road_building_finish
from .road_opening_plan import plan_setup_road
from .robber_policy import select_robber_move
from .turn_win_search import TurnWinPolicy

_PROTECTED_PRICING = "protected-pricing-v1"
_LEARNED_PRICING = "protected-pricing+conditional-logit-road-dev-v1"


class _PlannerEconomy:
    def __init__(
        self,
        config: TurnPlannerConfig | None,
        *,
        draft_opening: bool,
        hidden_vp_timing: bool,
        return_survival: bool = False,
    ):
        self.raw = PublicTurnPlannerPolicy() if config is None else PublicTurnPlannerPolicy(config)
        self._placement = (
            partial(draft_placement, return_survival=return_survival)
            if draft_opening
            else recipe_placement
        )
        self._hidden_vp_timing = hidden_vp_timing

    def _ordinary(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        return self._placement(view, self.raw.act(view))

    def act(self, view: Observation) -> Action:
        return choose_monopoly(
            view, self._ordinary(view), self._ordinary, holding_time=self._hidden_vp_timing
        )


class PlannerPolicy:
    """Plan openings and expansion destinations alongside scoring routes and certain finishes.

    Use one instance per player per game. Set road_building_finish=False for v7,
    destination_planning=False for v6, funding=False for v5, draft_opening=False
    for v4, or selective_robber=False for the v3 preset. Experimental bank-settlement
    presets retain their original behavior unless road_building_finish=True.
    """

    identity = "public-planner-v8+fourth-seat-road-grant"
    trade_identity = _LEARNED_PRICING
    _learned_on_older_presets = False
    _economy_type = _PlannerEconomy

    def __init__(
        self,
        config: TurnPlannerConfig | None = None,
        *,
        unblock_before_roll: bool = True,
        selective_robber: bool = True,
        draft_opening: bool | None = None,
        funding: bool | None = None,
        destination_planning: bool | None = None,
        bank_settlement: str = "off",
        road_building_finish: bool | None = None,
        learned_trades: bool | None = None,
        exact_trades: bool | None = None,
        fourth_seat_road_grant: bool | None = None,
        waiting_cost: bool = False,
        opening_urgency: bool = False,
        hidden_vp_timing: bool | None = False,
        return_survival: bool = False,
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
        else:
            self.identity = "public-planner-v6"
        if funding and self.identity != "public-planner-v6":
            self.identity += "+funding"
        if destination_planning is None:
            destination_planning = self.identity == "public-planner-v6"
        self._last_setup: tuple[Observation, Action] | None = None
        self.destination_plan = DestinationFollowThrough() if destination_planning else None
        if destination_planning:
            self.identity = (
                "public-planner-v7"
                if self.identity == "public-planner-v6"
                else self.identity + "+destinations"
            )
        if bank_settlement not in MODES:
            raise ValueError(f"unknown bank settlement mode: {bank_settlement}")
        self._bank_settlement = None
        if bank_settlement != "off":
            self._bank_settlement = BankSettlement(bank_settlement)
            self.identity += f"+bank-settlement-{bank_settlement}"
        if road_building_finish is None:
            road_building_finish = self.identity == "public-planner-v7"
        self._road_building_finish = road_building_finish
        if road_building_finish:
            self.identity = (
                "public-planner-v8"
                if self.identity == "public-planner-v7"
                else self.identity + "+road-building-finish"
            )
        if learned_trades is None:
            learned_trades = (
                self.identity in ("public-planner-v7", "public-planner-v8")
                or self._learned_on_older_presets
            )
        if hidden_vp_timing is None:
            hidden_vp_timing = self.identity == "public-planner-v8"
        self._learned_trades = learned_trades
        if type(self).trade_identity in (_LEARNED_PRICING, _PROTECTED_PRICING):
            self.trade_identity = _LEARNED_PRICING if learned_trades else _PROTECTED_PRICING
        if fourth_seat_road_grant is None:
            fourth_seat_road_grant = self.identity == "public-planner-v8"
        self._grant_opening = None
        if fourth_seat_road_grant:
            from .road_grant import FourthSeatOpening

            self._grant_opening = FourthSeatOpening()
        self._waiting_cost = waiting_cost
        self._priced_purchase: tuple[Observation, Action] | None = None
        self.waiting_cost_decision: dict | None = None
        if waiting_cost:
            self.identity += "+waiting-cost"
        self._opening_urgency = None
        self.opening_urgency_decision = None
        if opening_urgency:
            from .opening_urgency import OpeningUrgency

            self._opening_urgency = OpeningUrgency()
            self.identity += "+opening-urgency"
        if exact_trades is None:
            exact_trades = self.identity == "public-planner-v8" and self.trade_identity in (
                _LEARNED_PRICING,
                _PROTECTED_PRICING,
            )
        self._exact_trades = exact_trades
        if self._exact_trades:
            self.trade_identity += "+exact-need-v1"
        if fourth_seat_road_grant:
            self.identity += "+fourth-seat-road-grant"
        self._city_saving = EarlyCitySaving() if draft_opening else None
        self._economy = self._economy_type(
            config,
            draft_opening=draft_opening,
            hidden_vp_timing=hidden_vp_timing,
            return_survival=return_survival,
        )
        if funding:
            self._economy = FundingPolicy(self._economy)
        self._finisher = TurnWinPolicy(self._economy)

    def act(self, view: Observation) -> Action:
        if self._exact_trades and view.context.kind == "TRADE_RESPONSE":
            offer = view.context.offer
            if offer is None or not meets_trade_requirements(view, offer):
                return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        if self._opening_urgency is not None:
            self._opening_urgency.observe_turn(view)
        if self._grant_opening is not None and view.player_id == 3 and view.context.kind in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            return self._grant_opening.act(view, self)
        return self._ordinary_act(view)

    @property
    def road_grant_decision(self):
        return self._grant_opening.road_grant_decision if self._grant_opening else None

    @property
    def road_grant_fallback(self):
        return bool(self._grant_opening and self._grant_opening.road_grant_fallback)

    def _ordinary_act(self, view: Observation) -> Action:
        if self._priced_purchase is not None:
            previous, selected = self._priced_purchase
            if previous.context.version == view.context.version and previous == view:
                return next(action for action in view.legal_actions if action == selected)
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
        ordinary = action
        if self._road_building_finish and self._finisher.certified_action is not ordinary:
            route = find_road_building_finish(view)
            if route:
                return route[0]
        if self._city_saving is not None:
            action = self._city_saving.choose(view, action)
        prior_target = (
            self.destination_plan.target if self._waiting_cost and self.destination_plan else None
        )
        if self.destination_plan is not None and action is ordinary:
            funded = (
                isinstance(self._economy, FundingPolicy)
                and self._economy.committed_action is action
            )
            if self._finisher.certified_action is not action and not funded:
                action = self._plan_destination(view, action)
        if self._bank_settlement is not None:
            action = self._bank_settlement.choose(view, action)
        if (
            self._waiting_cost
            and self._priced_purchase is None
            and action.kind == "BUILD_SETTLEMENT"
            and self._finisher.certified_action is not action
        ):
            return self._price_settlement(view, action, prior_target)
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

    def _price_settlement(
        self, view: Observation, site: Action, prior_target: int | None
    ) -> Action:
        """Price the first eligible settlement while keeping its ordinary planning state."""
        ctx = view.context
        if ctx.kind != "PLAY_TURN" or not _context_supported(view):
            return site
        card = next((a for a in view.legal_actions if a.kind == "BUY_DEVELOPMENT_CARD"), None)
        if card is None or not 2 <= view.own_victory_points <= 6:
            return site
        rivals = [p.victory_points for p in view.players if p.player_id != view.player_id]
        if any(points > 8 for points in rivals):
            return site
        recipes = zip(
            view.hand, PUBLIC_BUILD_COSTS[site.kind], PUBLIC_BUILD_COSTS[card.kind], strict=True
        )
        if all(held >= build + buy for held, build, buy in recipes):
            return site

        from .waiting_cost import price_waiting_cost

        price = price_waiting_cost(view, site.target)
        selected = card if price is not None and price.buy_card else site
        self._priced_purchase = view, selected
        self.waiting_cost_decision = {
            "version": ctx.version,
            "turn": ctx.turn_number,
            "prior_target": prior_target,
            "stock": {"kind": site.kind, "target": site.target},
            "selected": {"kind": selected.kind, "target": selected.target},
            "funded": (
                isinstance(self._economy, FundingPolicy) and self._economy.committed_action is site
            ),
            "hand": list(view.hand),
            "own_points": view.own_victory_points,
            "rival_visible_points": rivals,
            "price": asdict(price) if price is not None else None,
        }
        return selected

    def _plan_destination(self, view: Observation, action: Action) -> Action:
        tracker = self.destination_plan
        if view.context.kind != "BUILD_INITIAL_ROAD":
            self._last_setup = None
            return tracker.choose(view, action)
        if self._last_setup is not None and self._last_setup[0] == view:
            return next(a for a in view.legal_actions if a == self._last_setup[1])

        # Return placements can claim or block a site provisionally named on the first pick.
        tracker.choose(view, action)
        opening = plan_setup_road(view, action, prior_target=tracker.target)
        if opening.target is not None and opening.connector is not None:
            alternate = None
            if opening.alternate_target is not None and opening.alternate_connector is not None:
                alternate = (opening.alternate_target, (opening.alternate_connector,))
            tracker.remember(opening.target, (opening.connector,), alternate=alternate)
        self._last_setup = view, opening.action
        return opening.action

    def building_point_ceiling(self, view: Observation) -> BuildingPointCeiling | None:
        """Report the public building-point bound for this decision."""
        return building_point_ceiling(view)

    def propose(self, view: Observation) -> TradeOffer | None:
        """Price a domestic offer while preserving a certified same-turn win."""
        if self._exact_trades:
            partners = eligible_trade_partners(view)
            if not partners:
                return None
            if partners != view.context.eligible_partners:
                view = replace(view, context=replace(view.context, eligible_partners=partners))
        offer = self._propose(view)
        if self._exact_trades and offer is not None and not meets_trade_requirements(view, offer):
            return None
        return offer

    def _propose(self, view: Observation) -> TradeOffer | None:
        self.opening_urgency_decision = None
        if self._learned_trades:
            from .learned_trade import propose_learned_trade

            offer = propose_learned_trade(view, self._finisher, exact_trades=self._exact_trades)
        else:
            from .priced_trade import protected_priced_trade_decision

            offer = protected_priced_trade_decision(
                view, finisher=self._finisher, exact_trades=self._exact_trades
            ).offer
        if offer is not None and self._road_building_finish and find_road_building_finish(view):
            return None
        if self._opening_urgency is not None:
            target = self.destination_plan.target if self.destination_plan is not None else None
            decision = self._opening_urgency.choose(view, offer, target)
            if decision is not None:
                if offer is None and decision.offer is not None:
                    from .turn_win_search import search_turn_win

                    if (
                        immediate_win_action(view) is not None
                        or self._finisher.pending_proof(view)
                        or search_turn_win(view).proof is not None
                        or (self._road_building_finish and find_road_building_finish(view))
                    ):
                        return None
                self.opening_urgency_decision = decision
                return decision.offer
        return offer


class V9PlannerBase(PlannerPolicy):
    """Planner settings shared by V9 and the directed opponents in its trading study."""

    def __init__(self, *args, return_survival=True, hidden_vp_timing=None, **kwargs):
        # The V9 release forecast the return pick and enabled holding-time inference
        # on its full planner preset. Earlier planners keep their recorded choices.
        super().__init__(
            *args, return_survival=return_survival, hidden_vp_timing=hidden_vp_timing, **kwargs
        )
