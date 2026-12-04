"""A trade policy can infer both the buyer's best price and competing sellers' supply."""

from .v10_competing_sellers import CompetitiveSeller, competitive_reply
from .v10_exchange_ladder import ExchangeLadder
from .v10_fast_market import FastAdaptiveMarket


class CompetitiveAdaptiveMarket(FastAdaptiveMarket):
    trade_identity = "adaptive-market-competing-sellers"

    def act(self, view):
        incumbent = super().act(view)
        selected = competitive_reply(view, incumbent)
        if selected != incumbent:
            self.research_changes[f"competition_to_{selected.kind}"] += 1
        return selected


class CompetitiveLadderMarket(ExchangeLadder, CompetitiveSeller):
    """Price outgoing offers on the ladder and assess competing sellers on incoming bids."""

    trade_identity = "multi-offer-premium-ladder+competing-sellers"
