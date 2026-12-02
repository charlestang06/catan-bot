"""Optional public BUY comparison for the frozen matched-board experiment."""

from __future__ import annotations

from dataclasses import dataclass

from .board import RulesConfig
from .contracts import Action, Observation
from .race_action_effects import BUY, TRADE, candidate_indices
from .race_action_effects_fit import _public_probe
from .race_ssl import (
    _covers,
    _geometry_recipes,
    _project_root,
    post_roll_decision,
    public_forecast_view,
)
from .turn_win_search import search_turn_win


@dataclass(frozen=True)
class BuyAlternative:
    action: Action
    buy_score: float
    alternative_score: float
    own_vp: int
    leading_rival_vp: int
    point_build_now: bool


def prefer_point_path(view: Observation, buy: Action) -> BuyAlternative | None:
    """Return a qualifying exact alternate root from the actor's current menu."""
    if buy.kind != BUY or view.rules != RulesConfig.standard() or not post_roll_decision(view):
        return None
    view = public_forecast_view(view)
    own = view.own_victory_points
    rival = max(p.victory_points for p in view.players if p.player_id != view.player_id)
    recipes = _geometry_recipes(view, view.player_id)
    if own >= view.rules.victory_points - 1 or (own < 5 and rival < 7) or not recipes:
        return None

    indices = candidate_indices(view)
    if indices is None or view.legal_actions[indices[-1]] is not buy:
        return None
    scores = _public_probe(view, indices, centered=False)[:, 0].tolist()
    alternatives = []
    for i, score in zip(indices[:-1], scores[:-1], strict=True):
        if score < 0.5 or score - scores[-1] < 0.125:
            continue
        action = view.legal_actions[i]
        funds_build = action.kind == TRADE and any(
            _covers(_project_root(view, action).hand, cost) for cost in recipes
        )
        if rival < 8 or funds_build:
            alternatives.append(BuyAlternative(action, scores[-1], score, own, rival, funds_build))
    if not alternatives:
        return None

    finish = search_turn_win(view)
    if finish.proof is not None or finish.status == "budget":
        return None
    return max(alternatives, key=lambda alternative: alternative.alternative_score)
