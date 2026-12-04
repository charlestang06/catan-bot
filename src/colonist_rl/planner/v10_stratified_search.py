"""V9 purchase search with all two-dice outcomes represented in each rotation."""

from functools import lru_cache

import numpy as np

from ..contracts import RESOURCES
from .road_plan_value import board_production
from .v9_discard_policy import DiscardValuePolicy
from .v9_search import search_values


class _StratifiedScenarios:
    def __init__(self):
        rng = np.random.default_rng(7032419)
        pairs = np.add.outer(np.arange(1, 7), np.arange(1, 7)).ravel()
        # Two shuffled copies of all 36 ordered outcomes give the 18
        # paths exactly the correct mean payout on every rotation. The four
        # individual rolls remain ordered to model exposure to each seven.
        self.dice = np.stack(
            [rng.permutation(np.tile(pairs, 2)).reshape(18, 4) for _ in range(5)], axis=1
        )
        self.hazard = rng.uniform(size=(18, 5))
        self.steal = rng.choice(5, (18, 5))
        self.strata = rng.permutation(18)
        self.shuffles = rng.random((18, 25))
        self.income = lru_cache(maxsize=32)(self._income)

    def _income(self, board, robber_tile):
        payouts = board_production(board).by_site_and_roll[:, self.dice]
        tile = board.tiles[robber_tile]
        if tile.number:
            # Project the initial robber until the first seven, as in V9's
            # existing forecast. Its future destination is unknown.
            before_seven = np.cumsum((self.dice == 7).reshape(len(self.dice), -1), axis=1) == 0
            blocked = (self.dice == tile.number) & before_seven.reshape(self.dice.shape)
            payouts[
                list(board.tile_vertices[robber_tile]), :, :, :, RESOURCES.index(tile.resource)
            ] -= blocked
        return payouts

    def apply_rolls(self, hand, gains, world, turn, limit):
        for roll in range(self.dice.shape[2]):
            seven = self.dice[world, turn, roll] == 7
            exposed = seven & (hand.sum(axis=1) > limit)
            if exposed.any():
                cards = hand[exposed]
                discard = cards // 2
                # Break odd-resource ties in V9's order, removing exactly
                # floor(total / 2) resources even from an unusual hand.
                remainder = cards.sum(axis=1) // 2 - discard.sum(axis=1)
                for extra in range(int(remainder.max())):
                    rows = np.flatnonzero(remainder > extra)
                    resource = (cards[rows] - 2 * discard[rows]).argmax(axis=1)
                    discard[rows, resource] += 1
                hand[exposed] -= discard
            hand += gains[:, turn, roll]


SCENARIOS = _StratifiedScenarios()


class StratifiedSearchPlanner(DiscardValuePolicy):
    def __init__(self):
        super().__init__()
        self.identity += "+stratified-economic-search"

    def _purchase_values(self, view):
        return search_values(view, scenarios=SCENARIOS)
