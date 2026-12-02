"""Full-game policy composed from public Catan planning strategies."""

from __future__ import annotations

from ..contracts import Action, Observation, TradeOffer
from .destination_roads import destination_evaluator
from .goal_trade import propose_goal_trade
from .immediate_turn_win import immediate_win_action
from .monopoly_policy import choose_monopoly
from .multi_plan_policy import EvaluatorFactory, compose_scores, recipe_placement
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlannerConfig, plan_turn
from .road_award_defense import defense_evaluator
from .robber_victim import select_victim
from .turn_win_search import TurnWinPolicy


class _PlannerEconomy:
    def __init__(
        self,
        config: TurnPlannerConfig,
        factories: tuple[EvaluatorFactory, ...],
        robber_victim: bool,
        monopoly: bool,
    ):
        self.raw = PublicTurnPlannerPolicy(config)
        self.factories = factories
        self.robber_victim = robber_victim
        self.monopoly = monopoly

    def _ordinary(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        evaluators = tuple(
            score for factory in self.factories if (score := factory(view)) is not None
        )
        if evaluators:
            return plan_turn(
                view, self.raw.config, evaluator=compose_scores(evaluators)
            ).first_action

        return recipe_placement(view, self.raw.act(view))

    def act(self, view: Observation) -> Action:
        action = self._ordinary(view)
        if self.monopoly:
            action = choose_monopoly(view, action, self._ordinary)
        if self.robber_victim and action.kind == "MOVE_ROBBER":
            decision = select_victim(view, action)
            if decision is not None:
                return decision.action
        return action


class PlannerPolicy:
    """Combine recipe openings, certain finishes, and public economic planning.

    Use one instance per player per game. Only the winning-turn solver carries
    a plan between decisions, and each step is checked against the fresh menu.
    """

    identity = "public-planner-v2"

    def __init__(
        self,
        config: TurnPlannerConfig | None = None,
        *,
        turn_proof: bool = True,
        monopoly: bool = True,
        robber_victim: bool = False,
        destination_roads: bool = False,
        road_defense: bool = False,
        goal_trades: bool = False,
    ):
        self.goal_trades = goal_trades
        factories = tuple(
            factory
            for enabled, factory in (
                (destination_roads, destination_evaluator),
                (road_defense, defense_evaluator),
            )
            if enabled
        )
        self._economy = _PlannerEconomy(
            config if config is not None else TurnPlannerConfig(),
            factories,
            robber_victim,
            monopoly,
        )
        self._finisher = TurnWinPolicy(self._economy, search=turn_proof, follow_through=turn_proof)

    def act(self, view: Observation) -> Action:
        winner = immediate_win_action(view)
        return winner if winner is not None else self._finisher.act(view)

    def propose(self, view: Observation) -> TradeOffer | None:
        if self.goal_trades:
            return None if immediate_win_action(view) is not None else propose_goal_trade(view)
        return self._economy.raw.propose(view)
