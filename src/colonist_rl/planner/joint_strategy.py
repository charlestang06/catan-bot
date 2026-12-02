"""Shared gameplay policies for placement and continuation comparisons."""

from __future__ import annotations

from ..contracts import Action, Observation
from .immediate_turn_win import immediate_win_action
from .monopoly_policy import choose_monopoly
from .opening_portfolios import OpeningPortfolio
from .opening_position_value import opening_slate, setup_stage

STRATEGIES = ("raw", "knight_city")


class GuardedStrategy:
    """Share immediate-win and Monopoly decisions across economic strategies."""

    def __init__(self, goal: str, *, monopoly: bool = True):
        if goal not in STRATEGIES:
            raise ValueError(f"unknown joint strategy {goal}")
        self.goal = goal
        self.monopoly = monopoly
        self.portfolio = OpeningPortfolio(goal, win_guard=False)

    def act(self, view: Observation) -> Action:
        winner = immediate_win_action(view)
        if winner is not None:
            return winner
        incumbent = self.portfolio.act(view)
        if self.monopoly:
            return choose_monopoly(view, incumbent, self.portfolio.act)
        return incumbent


def first_placement(view: Observation, incumbent: Action, mode: str) -> Action:
    """Scope fixed recipe scoring to the exact first settlement menu."""
    if mode not in ("raw", "recipe"):
        raise ValueError(f"unknown placement mode {mode}")
    if mode == "recipe" and setup_stage(view) == 1:
        return max(opening_slate(view, incumbent), key=lambda option: option.recipe_score).action
    return incumbent
