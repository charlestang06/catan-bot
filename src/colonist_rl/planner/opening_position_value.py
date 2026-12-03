"""Public opening candidate features and a terminal-outcome ranker."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation
from ..settlement_sites import settlement_exclusion
from ..successor_features import _second_setup_grant

SETUP_SETTLEMENT = "BUILD_INITIAL_SETTLEMENT"
_RECIPE_KINDS = ("BUILD_ROAD", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD", "BUILD_CITY")
_COSTS = np.asarray([PUBLIC_BUILD_COSTS[kind] for kind in _RECIPE_KINDS])
_PIPS = np.asarray([6 - abs(7 - n) if 2 <= n <= 12 and n != 7 else 0 for n in range(13)])
_rng = np.random.default_rng(180_2026)
_ROLLS = _rng.integers(1, 7, (2, 96, 16)).sum(axis=0)
FEATURE_NAMES = (
    *(f"{resource.lower()}_pips" for resource in RESOURCES),
    "site_pips",
    "resource_coverage",
    "number_coverage",
    "peak_roll_share",
    "scarcity_weighted_pips",
    "robber_exposure",
    "road_rate",
    "settlement_rate",
    "dev_rate",
    "city_rate",
    *(f"{resource.lower()}_initial_cards" for resource in RESOURCES),
    "best_port_ratio",
    "port_production",
    "frontier_sites",
    "frontier_pips",
    "complementary_pair",
    *(f"roll_{roll}_affordable_{kind.lower()}" for roll in (8, 16) for kind in _RECIPE_KINDS),
)


@dataclass(frozen=True)
class OpeningCandidate:
    action: Action
    features: tuple[float, ...]
    recipe_score: float


def setup_stage(view: Observation) -> int | None:
    """Return the modeled setup decision number for a standard live menu."""
    if view.context.kind != SETUP_SETTLEMENT or view.rules != RulesConfig.standard():
        return None
    own_count = sum(b.owner == view.player_id for b in view.buildings)
    if own_count < 2 and view.legal_actions:
        return own_count + 1
    return None


def expected_recipe_access(production, hand, rolls):
    """Probability of holding each recipe under shared rolls, before spending."""
    available = production[rolls].sum(axis=1) + hand
    return np.mean(np.all(available[:, None, :] >= _COSTS, axis=2), axis=0)


def _recipe_rates(pips):
    per_card = np.divide(pips, _COSTS, out=np.full(_COSTS.shape, np.inf), where=_COSTS > 0)
    return per_card.min(axis=1)


def _pair_quality(pips):
    rates = _recipe_rates(pips)
    return pips.sum() + rates @ (1.0, 1.0, 1.7, 2.0) + 1.2 * np.count_nonzero(pips)


def opening_slate(
    view: Observation,
    incumbent: Action,
    *,
    include_remaining: bool = False,
    start_from_recipe: bool = False,
) -> tuple[OpeningCandidate, ...]:
    """Shortlist four sites, optionally starting from the recipe pick or appending all legal sites."""
    stage = setup_stage(view)
    if stage is None or not any(action is incumbent for action in view.legal_actions):
        raise ValueError("need an original action from a standard settlement setup menu")
    if any(a.kind != "BUILD_SETTLEMENT" or a.target is None for a in view.legal_actions):
        raise ValueError("setup settlement menu contains a non-settlement action")

    board = view.board
    count = len(board.vertices)
    production = np.zeros((count, 13, len(RESOURCES)), dtype=np.int16)
    rarity = np.zeros(len(RESOURCES), dtype=float)
    tile_sources = [[] for _ in board.vertices]
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        if tile.number:
            resource = RESOURCES.index(tile.resource)
            rarity[resource] += _PIPS[tile.number]
            for vertex in vertices:
                production[vertex, tile.number, resource] += 1
                tile_sources[vertex].append(tile.number)
    pips_by_site = np.einsum("vnr,n->vr", production, _PIPS)
    scarcity = rarity.mean() / np.maximum(rarity, 1)
    existing = tuple(b.vertex for b in view.buildings if b.owner == view.player_id)
    existing_rolls = production[list(existing)].sum(axis=0)
    existing_pips = pips_by_site[list(existing)].sum(axis=0)
    occupied = {road.edge for road in view.roads}
    enemies = {b.vertex for b in view.buildings if b.owner != view.player_id}
    open_neighbors = [set() for _ in board.vertices]
    for index, (a, b) in enumerate(board.edges):
        if index not in occupied:
            open_neighbors[a].add(b)
            open_neighbors[b].add(a)

    publicly_known_hand = replace(view, bank=None)
    ranked = {}
    for action in view.legal_actions:
        site = action.target
        total = existing_pips + pips_by_site[site]
        rates = _recipe_rates(total)
        coverage = np.count_nonzero(total)
        production_by_roll = existing_rolls + production[site]
        distinct_numbers = np.count_nonzero(production_by_roll.sum(axis=1))
        peak_share = max(production_by_roll.sum(axis=1) * _PIPS) / max(1, total.sum())
        robber_exposure = max(
            (_PIPS[n] for v in (*existing, site) for n in tile_sources[v]), default=0
        )
        blocked = settlement_exclusion(board, view.buildings + (Building(site, view.player_id),))
        frontier = {
            reached
            for first in open_neighbors[site] - enemies
            for reached in open_neighbors[first]
            if reached not in blocked
        }
        frontier_pips = max((pips_by_site[v].sum() for v in frontier), default=0)

        ports = np.full(len(RESOURCES), 4)
        owned = (*existing, site)
        for port in board.ports:
            if any(vertex in port.vertices for vertex in owned):
                indices = slice(None) if port.resource is None else RESOURCES.index(port.resource)
                ports[indices] = np.minimum(ports[indices], port.ratio)
        port_production = float(total @ (1 / ports - 1 / 4))
        complement = 0.0
        if stage == 1:
            available = (a.target for a in view.legal_actions if a.target not in blocked)
            fallback_pairs = sorted(
                (_pair_quality(total + pips_by_site[v]) for v in available), reverse=True
            )[:3]
            if fallback_pairs:
                complement = float(np.mean(fallback_pairs) - _pair_quality(total))
        grant = (
            _second_setup_grant(publicly_known_hand, site) if stage == 2 else (0,) * len(RESOURCES)
        )
        if grant is None:
            raise ValueError("standard setup resource grant was unavailable")
        hand = np.asarray(view.hand) + grant
        access = tuple(
            expected_recipe_access(production_by_roll, hand, _ROLLS[:, :roll]) for roll in (8, 16)
        )
        site_pips = int(pips_by_site[site].sum())
        recipe_score = (
            _pair_quality(total)
            + 2.2 * port_production
            + 0.20 * frontier_pips
            + 0.25 * complement
            + 2.0 * access[0].sum()
        )
        features = (
            *total,
            site_pips,
            coverage,
            distinct_numbers,
            peak_share,
            total @ scarcity,
            robber_exposure,
            *rates,
            *grant,
            min(ports),
            port_production,
            len(frontier),
            frontier_pips,
            complement,
            *access[0],
            *access[1],
        )
        candidate = OpeningCandidate(action, tuple(map(float, features)), float(recipe_score))
        frontier_score = frontier_pips + 2.5 * port_production + 0.4 * len(frontier)
        ranked[action] = (candidate, site_pips, frontier_score)

    slate = _shortlist(ranked, incumbent, include_remaining=include_remaining)
    if start_from_recipe:
        recipe = max(slate[:4], key=lambda option: option.recipe_score)
        if recipe.action is not incumbent:
            return _shortlist(ranked, recipe.action, include_remaining=include_remaining)
    return slate


def _shortlist(
    ranked, incumbent: Action, *, include_remaining: bool
) -> tuple[OpeningCandidate, ...]:
    slate = [ranked[incumbent][0]]
    alternatives = [entry for action, entry in ranked.items() if action is not incumbent]
    orderings = (
        lambda entry: (entry[1], entry[0].recipe_score),
        lambda entry: entry[0].recipe_score,
        lambda entry: (entry[2], entry[0].recipe_score),
    )
    for ordering in orderings:
        if alternatives:
            candidate = max(alternatives, key=ordering)
            slate.append(candidate[0])
            alternatives.remove(candidate)
    if include_remaining:
        alternatives.sort(key=lambda entry: entry[0].recipe_score, reverse=True)
        slate.extend(entry[0] for entry in alternatives)
    return tuple(slate)


@dataclass(frozen=True)
class OpeningEstimator:
    """One ridge model per settlement stage, in original feature units."""

    weights: tuple[tuple[float, ...], ...]

    def value(self, stage, features):
        return float(np.dot(self.weights[stage - 1], features))

    def best_index(self, stage: int, feature_rows) -> int:
        scores = [self.value(stage, features) for features in feature_rows]
        best = max(range(len(scores)), key=scores.__getitem__)
        return best if scores[best] > scores[0] + 0.015 else 0


def fit_opening_estimator(groups) -> OpeningEstimator:
    """Fit centered within-menu targets with equal weight per sampled menu."""
    weights = []
    for stage in (1, 2):
        rows = [
            (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
            for phase, x, y in groups
            if phase == stage
        ]
        if not rows:
            raise ValueError(f"no terminal outcomes for settlement stage {stage}")
        x = np.concatenate([(f - f.mean(axis=0)) / np.sqrt(len(f)) for f, _ in rows])
        y = np.concatenate([(t - t.mean()) / np.sqrt(len(t)) for _, t in rows])
        scale = np.maximum(0.05, np.sqrt(np.sum(x**2, axis=0) / len(rows)))
        normalized = x / scale
        covariance = normalized.T @ normalized / len(rows)
        signal = normalized.T @ y / len(rows)
        weight = np.linalg.solve(covariance + 0.5 * np.eye(len(scale)), signal) / scale
        weights.append(tuple(map(float, weight)))
    return OpeningEstimator(tuple(weights))
