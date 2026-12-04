"""Public-observation V9 player for four-seat games and JSettlers Practice."""

from collections import Counter

from .immediate_turn_win import immediate_win_action
from .v9_draft import NeuralDraftPolicy
from .v9_learned import LearnedPolicy
from .v9_search import KINDS, search_values


class V9Policy(LearnedPolicy):
    """Use learned race values for purchases and consult a shared-world search at disagreements."""

    def __init__(self):
        super().__init__()
        self.identity = "public-planner-v9"
        self.search_counts = Counter()

    def _purchase_values(self, view):
        return search_values(view)

    def act(self, view):
        move = super().act(view)
        ctx = view.context
        if ctx.kind == "BUILD_INITIAL_SETTLEMENT":
            return NeuralDraftPolicy.opening_choice(view, move)
        if (
            ctx.kind != "PLAY_TURN"
            or not ctx.has_rolled
            or ctx.free_roads
            or move.kind not in KINDS
            or len(view.legal_actions) < 2
        ):
            return move
        if self._finisher.certified_action is move or immediate_win_action(view) is not None:
            return move
        # A candidate who already knows how to win this turn must keep its certified path.
        if self._safe(view):
            return move
        values = self._purchase_values(view)
        if move not in values:
            return move
        best = max(values, key=lambda option: (values[option], option == move))
        self.search_counts["compared"] += 1
        if best != move:
            self.search_counts["disagreements"] += 1
            # A speculative saving decision must outweigh the loss of a funded building or card.
            override = 0.28 + 0.18 * (best.kind == "END_TURN" and move.kind != "BUILD_ROAD")
            if values[best] > values[move] + override:
                self.search_counts["overrides"] += 1
                return best
        return move
