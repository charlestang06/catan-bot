"""One public, menu-legal card-first choice per game on the registered fork support."""

import runpy
from collections import Counter
from pathlib import Path

from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action

_STUDY = runpy.run_path(str(Path(__file__).resolve().parents[1] / "study.py"))
choices = _STUDY["choices"]
SETTLE = _STUDY["SETTLE"]
CARD = _STUDY["CARD"]


class CardFirstPlanner(PlannerPolicy):
    """Buy a development card once when stock selects a competing legal settlement."""

    def __init__(self):
        super().__init__()
        self.identity += "+card-first-once"
        self.stats = Counter()
        self.decisions = []
        self._changed_view = None

    def act(self, view):
        if self._changed_view is not None:
            if (
                view.context.version == self._changed_view.context.version
                and view == self._changed_view
            ):
                return next(action for action in view.legal_actions if action.kind == CARD)
            return super().act(view)

        previous_target = self.destination_plan.target
        stock = super().act(view)
        if stock.kind != SETTLE:
            return stock
        alternatives = choices(view, stock, previous_target)
        if alternatives is None:
            return stock
        self.stats["eligible"] += 1
        if self._finisher.certified_action is stock or immediate_win_action(view) is stock:
            self.stats["protected_win"] += 1
            return stock
        settle, card = alternatives
        assert settle is stock
        self._changed_view = view
        self.stats["fired"] += 1
        self.decisions.append(
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "stock": {"kind": stock.kind, "target": stock.target},
                "selected": {"kind": card.kind, "target": card.target},
                "prior_target": previous_target,
                "funded": self._economy.committed_action is stock,
                "hand": list(view.hand),
                "own_points": view.own_victory_points,
                "rival_visible_points": [
                    p.victory_points for p in view.players if p.player_id != view.player_id
                ],
            }
        )
        return card


# The frozen matched arena imports this name for its experimental seat.
ExpansionChoicePlanner = CardFirstPlanner
