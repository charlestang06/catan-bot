"""A public, one-offer domestic settlement financing forecast."""

from dataclasses import replace
from functools import lru_cache

import numpy as np
from race import _RESOURCE_WEIGHTS, MAX_ROADS, PATHS, _affordable, _hands, _opportunities

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner.priced_trade import _prices
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.planner.road_plan_value import (
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    board_production,
    maritime_ratios,
)
from colonist_rl.settlement_sites import settlement_exclusion

CITY = np.array((0, 0, 0, 2, 3))
CARD = np.array((0, 0, 1, 1, 1))
UNIT = np.eye(5, dtype=int)
PRICES = tuple(np.array(p) for p in _prices((2, 2, 2, 2, 2)))


def resources(view, board):
    yields = np.zeros((4, 13, 5), dtype=int)
    for b in view.buildings:
        yields[b.owner] += b.level * board.by_site_and_roll[b.vertex]
    tile = view.board.tiles[view.robber_tile]
    if tile.number:
        for b in view.buildings:
            if b.vertex in view.board.tile_vertices[view.robber_tile]:
                yields[b.owner, tile.number, RESOURCES.index(tile.resource)] -= b.level
    return yields


def access(view, board):
    blocked = settlement_exclusion(view.board, view.buildings)
    data = []
    for q, p in enumerate(view.players):
        d = _distances(replace(view, player_id=q), view.roads, min(MAX_ROADS, p.roads_left))
        vertices = [
            np.array([v for v in d if d[v] == n and v not in blocked], dtype=int)
            for n in range(MAX_ROADS + 1)
        ]
        homes = [b.vertex for b in view.buildings if b.owner == q]
        ratios = maritime_ratios(board.ports, homes)
        production = board.pips[homes].sum(axis=0) if homes else np.zeros(5)
        value = board.pips @ (_RESOURCE_WEIGHTS + 0.25 * (production < 4))
        for v, port in board.ports.items():
            improved = [
                i
                for i, r in enumerate(RESOURCES)
                if port.resource in (None, r) and ratios[i] > port.ratio
            ]
            value[v] += min(3.0, sum(production[i] for i in improved) / 4)
        city = bool(p.cities_left and any(b.owner == q and b.level == 1 for b in view.buildings))
        direct = bool(p.settlements_left and len(vertices[0]))
        data.append((vertices, ratios, np.exp(np.clip(0.22 * (value - 8), -5, 4)), city, direct))
    return data


def readiness(hands, direct, city):
    # Rank progress using v8's goal-trade recipe weights and comparable 1-point recipes.
    score = 0.8 * np.minimum(hands, CARD).sum(axis=1) / 3
    if direct:
        score = np.maximum(score, 1.2 * np.minimum(hands, SETTLEMENT_COST).sum(axis=1) / 4)
    if city:
        score = np.maximum(score, 1.3 * np.minimum(hands, CITY).sum(axis=1) / 5)
    return score


def point(hands, direct, city):
    return (direct & (hands >= SETTLEMENT_COST).all(axis=1)) | (city & (hands >= CITY).all(axis=1))


def offer(view, seat, hands, access_data, bank):
    own = hands[seat]
    _, ratios, _, city, direct = access_data[seat]
    # Released goal offers cannot be proposed when the proposer already has a direct
    # scoring building. An equal point from an existing port or bank is also an outside option.
    payable = _affordable(own, SETTLEMENT_COST, ratios, bank) | (
        city & _affordable(own, CITY, ratios, bank)
    )
    missing = np.maximum(SETTLEMENT_COST - own, 0)
    eligible = (missing.sum(axis=1) == 1) & ~payable
    if not direct or not np.any(eligible):
        return np.zeros(PATHS), np.array(own)
    acceptance = np.zeros(PATHS)
    best = np.full(PATHS, -1.0)
    after = np.array(own)
    for i in range(4):
        need = eligible & (missing[:, i] == 1)
        if not np.any(need):
            continue
        for give in PRICES:
            if give[i]:
                continue
            proposed = own - give + UNIT[i]
            qualified = need & (proposed >= SETTLEMENT_COST).all(axis=1)
            if not np.any(qualified):
                continue
            # Choose one recipient by *marginal* public support, without choosing
            # whomever happens to hold the card inside a given simulated world.
            chances = []
            for partner, original in enumerate(hands):
                if partner == seat:
                    continue
                _, _, _, pcity, pdirect = access_data[partner]
                valid = original[:, i] >= 1
                changed = original - UNIT[i] + give
                prior = point(original, pdirect, pcity)
                post = point(changed, pdirect, pcity)
                difference = readiness(changed, pdirect, pcity) - readiness(
                    original, pdirect, pcity
                )
                safe = valid & ~(prior & ~post)
                if view.players[partner].victory_points >= view.rules.victory_points - 1:
                    safe &= ~(post & ~prior)
                useful = (difference > 1e-8) | (post & ~prior)
                neutral = (difference >= -1e-8) & ~useful
                chances.append(np.mean(safe * (0.75 * useful + 0.30 * neutral)))
            chance = max(chances, default=0.0)
            utility = chance - 0.08 * (give.sum() - 1)
            use = qualified & (chance > 0) & (utility > best)
            best[use] = utility
            acceptance[use] = chance
            after[use] = proposed[use]
    return acceptance, after


@lru_cache(maxsize=8)
def opportunities(view):
    order, original = _opportunities(view)
    updated = original.copy()
    board = board_production(view.board)
    layout = access(view, board)
    yields = resources(view, board)
    bank = np.tile(view.bank if view.bank is not None else (99,) * 5, (PATHS, 1))
    hands = [_hands(view, q).astype(float) for q in range(4)]
    offers = []
    for t, seat in enumerate(order):
        if not t:
            # In the native arena the optional focal offer preceded the recorded menu.
            offers.append(0.0)
            continue
        grants = yields[:, ROLLS[:PATHS, t - 1], :].copy()
        scarce = grants.sum(axis=0) > bank
        grants = np.where(
            scarce, np.where((grants > 0).sum(axis=0) == 1, np.minimum(grants, bank), 0), grants
        )
        bank = bank - grants.sum(axis=0)
        for q in range(4):
            hands[q] += grants[q]
        chance, after = offer(view, seat, hands, layout, bank)
        offers.append(float(chance.mean()))
        if not np.any(chance):
            continue
        vertices, ratios, quality, city, _ = layout[seat]
        weights = np.zeros_like(updated[t])
        for roads, sites in enumerate(vertices):
            if len(sites):
                feasible = _affordable(after, SETTLEMENT_COST + roads * ROAD_COST, ratios, bank)
                weights[:, sites] = feasible[:, None] * quality[sites] * np.exp(-1.35 * roads)
        outside = (
            0.43
            + 0.9 * city * _affordable(after, CITY, ratios, bank)
            + 0.5 * _affordable(after, CARD, ratios, bank)
        )
        weights /= (outside + weights.sum(axis=1))[:, None]
        updated[t] = (1 - chance[:, None]) * original[t] + chance[:, None] * weights
    return order, updated, offers


def predict_trade(view, site):
    order, probs, offers = opportunities(view)
    neighbors = list(board_production(view.board).edges_by_neighbor[site])
    survival = np.ones(PATHS)
    exact = np.zeros(4)
    adjacent = np.zeros(4)
    turn = []
    for t, q in enumerate(order):
        one = probs[t, :, site]
        other = probs[t][:, neighbors].sum(axis=1)
        a = float(np.mean(survival * one))
        b = float(np.mean(survival * other))
        exact[q] += a
        adjacent[q] += b
        turn.append(a + b)
        survival *= np.maximum(0, 1 - one - other)
    return {
        "exact": exact.tolist(),
        "adjacent": adjacent.tolist(),
        "open": float(survival.mean()),
        "first_at_offset": turn,
        "estimated_acceptance_by_offset": offers,
    }
