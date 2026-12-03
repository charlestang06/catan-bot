"""Optional v6 proposer; ordinary decisions delegate to the published planner."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "trade-scorer-replay"))
from learned_trade import HumanChoiceRanker, LearnedFallbackPolicy


class TrackedRanker:
    """Keep the origin of the chosen price without relying on its generated ID."""
    def __init__(self):
        self.base = HumanChoiceRanker.load()
        self.last = None

    def fallback(self, view):
        self.last = self.base.fallback(view)
        return self.last


class PassAwarePlanner(LearnedFallbackPolicy):
    trade_identity = "protected-pricing+conditional-logit-road-dev+recipient-pass"

    def __init__(self, should_pass):
        super().__init__(TrackedRanker())
        self.should_pass = should_pass
        self.considered = None
        self.withheld = False

    def propose(self, view):
        self.ranker.last = None
        self.considered = None
        self.withheld = False
        # Inherited implementation dispatches v6's protected offer first and runs
        # the exact same-turn finish guards before returning a fallback offer.
        offer = super().propose(view)
        if offer is None or offer is not self.ranker.last:
            return offer
        self.considered = offer
        self.withheld = bool(self.should_pass(view, offer))
        return None if self.withheld else offer


def pass_planner():
    sys.path.insert(0, str(HERE.parent / "model"))
    from pass_model import should_pass
    return PassAwarePlanner(should_pass)
