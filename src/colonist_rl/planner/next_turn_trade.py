"""One-roll public proxy for the opponent's next build after an offer."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Observation, PublicPlayer, ResourceVector
from ..incoming_trade_risk import affordable_build_points
from ..public_round_forecast import DICE_WEIGHTS, _public_roll_demands
from ..settlement_sites import connected_settlement_sites

_SETTLEMENT = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]


@dataclass(frozen=True)
class NextTurnTradeRisk:
    options: tuple[tuple[ResourceVector, int], ...]
    production: tuple[tuple[int, ResourceVector], ...]
    points_to_win: int
    contested_settlement: bool

    @classmethod
    def from_view(cls, view: Observation, partner: PublicPlayer, options):
        own = next(p for p in view.players if p.player_id == view.player_id)
        sites = set()
        if own.settlements_left and partner.settlements_left:
            sites = set(
                connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id)
            ).intersection(
                connected_settlement_sites(
                    view.board, view.buildings, view.roads, partner.player_id
                )
            )
        demands = _public_roll_demands(
            view.board, view.buildings, view.robber_tile, partner.player_id
        )
        distribution = Counter()
        for weight, (_, production) in zip(DICE_WEIGHTS, demands, strict=True):
            distribution[production] += weight
        return cls(
            options,
            tuple((weight, cards) for cards, weight in distribution.items()),
            view.rules.victory_points - partner.victory_points,
            bool(sites),
        )

    def measure(self, before: ResourceVector, after: ResourceVector, immediate_gain: int):
        """Additional point access and newly enabled wins under identical rolls."""
        points = wins = 0
        for weight, cards in self.production:
            hold = tuple(h + n for h, n in zip(before, cards, strict=True))
            traded = tuple(h + n for h, n in zip(after, cards, strict=True))
            hold_points = affordable_build_points(hold, self.options)
            trade_points = affordable_build_points(traded, self.options)
            extra = max(0, trade_points - hold_points - immediate_gain)
            if self.contested_settlement:
                opens_site = all(h >= c for h, c in zip(traded, _SETTLEMENT, strict=True)) and any(
                    h < c for h, c in zip(hold, _SETTLEMENT, strict=True)
                )
                extra += 0.5 * opens_site
            points += weight * extra
            wins += weight * (hold_points < self.points_to_win <= trade_points)
        return points / 36, wins / 36
