"""Forecast the public snake draft conditional on a candidate first settlement."""

from __future__ import annotations

import numpy as np

from ..contracts import RESOURCES
from .opening_position_value import _COSTS, _PIPS, _ROLLS, _pair_quality, setup_stage


class SnakeForecast:
    """Quality-weighted and uniform legal rollouts over the same public geometry."""

    def __init__(self, view, *, draws=256):
        if setup_stage(view) != 1:
            raise ValueError("forecast needs a standard first settlement menu")
        self.seat = len(view.buildings)
        self.order = (*range(self.seat + 1, 4), *range(3, self.seat, -1))
        self.draws = draws
        count = len(view.board.vertices)
        self.excludes = np.eye(count, dtype=bool)
        for a, b in view.board.edges:
            self.excludes[a, b] = self.excludes[b, a] = True
        self.legal = np.zeros(count, dtype=bool)
        self.legal[[action.target for action in view.legal_actions]] = True
        self.production = np.zeros((count, 13, len(RESOURCES)), dtype=np.int16)
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
            if tile.number:
                self.production[vertices, tile.number, RESOURCES.index(tile.resource)] += 1
        self.pips = np.einsum("vnr,n->vr", self.production, _PIPS)
        self.quality = np.asarray([_pair_quality(pips) for pips in self.pips])
        self.pair_quality = np.asarray([
            [_pair_quality(first + second) for second in self.pips] for first in self.pips
        ])
        rng = np.random.default_rng(662104)
        self.noise = rng.gumbel(size=(len(self.order), draws, count))

    def survival(self, first):
        eligible = self.legal & ~self.excludes[first]
        uniform = np.broadcast_to(eligible, (self.draws, len(eligible))).copy()
        weighted = uniform.copy()
        first_picks = {}
        for step, seat in enumerate(self.order):
            noise = self.noise[step]
            uniform_pick = np.argmax(np.where(uniform, noise, -np.inf), axis=1)
            uniform &= ~self.excludes[uniform_pick]
            score = (
                self.pair_quality[first_picks[seat]] if seat in first_picks else self.quality
            )
            weighted_pick = np.argmax(np.where(weighted, noise + score / 2.5, -np.inf), axis=1)
            weighted &= ~self.excludes[weighted_pick]
            first_picks[seat] = weighted_pick
        return eligible, uniform, weighted

    def candidate(self, option, weight):
        first = option.action.target
        eligible, uniform, weighted = self.survival(first)
        sites = np.flatnonzero(eligible)
        production = self.production[first] + self.production[sites]
        grant = self.production[sites].sum(axis=1)
        available = production[:, _ROLLS[:, :8]].sum(axis=2) + grant[:, None, :]
        # A road, development card or city needs no speculative settlement access.
        costs = _COSTS[[0, 2, 3]]
        affordable = (available[:, :, None, :] >= costs).all(axis=3).any(axis=2).mean(axis=1)
        pair = self.pair_quality[first, sites]
        value = pair + 4 * affordable
        best_uniform = np.where(uniform[:, sites], value, -np.inf).max(axis=1).mean()
        best_weighted = np.where(weighted[:, sites], value, -np.inf).max(axis=1).mean()
        expected = (1 - weight) * best_uniform + weight * best_weighted
        recipe_complement = np.sort(pair)[-3:].mean() - self.quality[first]
        probability = (1 - weight) * uniform.mean(axis=0) + weight * weighted.mean(axis=0)
        best_sites = sorted(sites, key=lambda site: self.pair_quality[first, site], reverse=True)
        return {
            "site": first,
            "recipe_score": option.recipe_score,
            "score": float(option.recipe_score + .25 * (
                expected - self.quality[first] - recipe_complement
            )),
            "expected_pair_value": float(expected),
            "recipe_top_three": [
                {"site": int(site), "survival": float(probability[site])}
                for site in best_sites[:3]
            ],
        }
