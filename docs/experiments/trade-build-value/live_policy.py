"""Opt-in policy for a driver which calls only act(view) and propose(view)."""

from candidate import ForecastRanker, LearnedFallbackPolicy
from forecast import PublicPrefixTracker


class TournamentBuildValuePolicy(LearnedFallbackPolicy):
    """Use a separate instance per seat and game, like the ordinary v5 planner."""

    trade_identity = "protected-pricing+championship-build-value-v1"

    def __init__(self):
        self.forecast_tracker = PublicPrefixTracker()
        super().__init__(ForecastRanker("history", self.forecast_tracker))

    def act(self, view):
        self.forecast_tracker.observe(view)
        return super().act(view)

    def propose(self, view):
        self.forecast_tracker.observe(view)
        return super().propose(view)
