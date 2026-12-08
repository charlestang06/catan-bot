"""Experimental composition of exact Catan choices and projected position scores."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict

from ..contracts import Action, Observation
from .immediate_turn_win import immediate_win_action
from .joint_strategy import GuardedStrategy
from .monopoly_policy import choose_monopoly
from .opening_position_value import opening_slate, setup_stage
from .public_turn_planner import PositionEvaluator, _context_supported, plan_turn
from .robber_victim import select_victim

EvaluatorFactory = Callable[[Observation], PositionEvaluator | None]


def recipe_placement(view: Observation, incumbent: Action) -> Action:
    """Use the existing fixed recipe comparator at each initial settlement."""
    if setup_stage(view) in (1, 2):
        return max(opening_slate(view, incumbent), key=lambda option: option.recipe_score).action
    return incumbent


def compose_scores(evaluators: Iterable[PositionEvaluator]) -> PositionEvaluator:
    """Apply independent deltas to the same baseline and the same projected state."""
    evaluators = tuple(evaluators)

    def score(view, projected, baseline):
        return baseline + sum(
            evaluator(view, projected, baseline) - baseline for evaluator in evaluators
        )

    return score


class MultiPlanPolicy:
    """Guard wins, evaluate competing legal spending plans, and optionally pick a victim."""

    def __init__(
        self,
        *,
        goal: str = "raw",
        victim: bool = False,
        monopoly: bool = True,
        factories: tuple[EvaluatorFactory, ...] = (),
    ):
        if factories and goal != "raw":
            raise ValueError("projected scoring is defined for the raw turn planner")
        self.parent = GuardedStrategy(goal, monopoly=monopoly)
        self.monopoly = monopoly
        self.factories = factories
        self.victim = victim
        self.victim_changes: list[dict] = []
        self.evaluator_activations = 0

    def act(self, view: Observation) -> Action:
        if self.factories and len(view.legal_actions) > 1 and _context_supported(view):
            winner = immediate_win_action(view)
            if winner is not None:
                return winner
            evaluators = tuple(
                scorer for factory in self.factories if (scorer := factory(view)) is not None
            )
            if evaluators:
                self.evaluator_activations += 1
                evaluate = compose_scores(evaluators)

                def ordinary(position: Observation) -> Action:
                    return plan_turn(position, evaluator=evaluate).first_action

                incumbent = ordinary(view)
                if self.monopoly:
                    return choose_monopoly(view, incumbent, ordinary)
                return incumbent
        incumbent = self.parent.act(view)
        if not self.victim or incumbent.kind != "MOVE_ROBBER":
            return incumbent
        decision = select_victim(view, incumbent)
        if decision is None or decision.action is incumbent:
            return incumbent
        selected = decision.action
        if (
            selected.target != incumbent.target
            or selected.partner is None
            or selected.partner == incumbent.partner
        ):
            raise ValueError("victim-only policy changed more than the victim")
        self.victim_changes.append(
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "raw": asdict(incumbent),
                "selected": asdict(selected),
                "public_scores": [asdict(score) for score in decision.scores],
            }
        )
        return selected
