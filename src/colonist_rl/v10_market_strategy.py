"""A trade policy can infer both the buyer's best price and competing sellers' supply."""

from .v10_competing_sellers import competitive_reply
from .v10_fast_market import FastAdaptiveMarket


class CompetitiveAdaptiveMarket(FastAdaptiveMarket):
    trade_identity = "adaptive-market-competing-sellers"

    def act(self, view):
        incumbent = super().act(view)
        selected = competitive_reply(view, incumbent)
        if selected != incumbent:
            self.research_changes[f"competition_to_{selected.kind}"] += 1
        return selected
