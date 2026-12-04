"""Public competing-arrival forecast for one open settlement site on a four-player board."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner.road_continuation import _distances
from colonist_rl.planner.road_plan_value import (
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    board_production,
    maritime_ratios,
)
from colonist_rl.settlement_sites import settlement_exclusion

WINDOW = 8
PATHS = 24
MAX_ROADS = 3
_RESOURCE_WEIGHTS = np.array([1.00, 1.05, 0.85, 1.40, 1.25])


def _hands(view, seat):
    if seat == view.player_id:
        return np.tile(view.hand, (PATHS, 1))
    possibilities = possible_trade_hands(view, seat)
    if possibilities:
        ranks = ((np.arange(PATHS) * 5 + 7 * seat) % PATHS + 0.5) / PATHS
        return np.asarray(possibilities)[(ranks * len(possibilities)).astype(int)]
    # Partial replay observers can lack a consistent bounded ledger. Preserve the
    # public card count, using their expectation or a uniform mix in that case.
    count = view.players[seat].resource_count
    belief = next((b for b in view.beliefs if b.player_id == seat), None)
    expected = np.asarray(belief.expected if belief else np.ones(5), dtype=float)
    weights = expected / expected.sum() if expected.sum() else np.full(5, 0.2)
    return np.tile(weights * count, (PATHS, 1))


def _affordable(hands, cost, ratios, bank):
    balance = hands - cost
    shortages = np.maximum(-balance, 0)
    donors = (np.maximum(balance, 0) // ratios).sum(axis=1)
    return (shortages.sum(axis=1) <= donors) & (shortages <= bank).all(axis=1)


@lru_cache(maxsize=16)
def _opportunities(view):
    """Per-seat, per-vertex settlement probabilities at the eight successive turns."""
    if len(view.players) != 4 or [p.player_id for p in view.players] != list(range(4)):
        raise ValueError("the forecast requires four players in absolute seat order")
    order = [(view.context.turn_owner + t) % 4 for t in range(WINDOW)]
    board = board_production(view.board)
    vertex_count = len(view.board.vertices)
    excluded = settlement_exclusion(view.board, view.buildings)
    income = np.zeros((4, 13, 5), dtype=int)
    for b in view.buildings:
        income[b.owner] += b.level * board.by_site_and_roll[b.vertex]
    tile = view.board.tiles[view.robber_tile]
    if tile.number:
        on_tile = view.board.tile_vertices[view.robber_tile]
        for building in view.buildings:
            if building.vertex in on_tile:
                income[building.owner, tile.number, RESOURCES.index(tile.resource)] -= (
                    building.level
                )
    # Unknown bank quantities are effectively unconstrained within this short forecast.
    bank = np.tile(view.bank if view.bank is not None else (99,) * 5, (PATHS, 1))
    hands = [_hands(view, seat).astype(float) for seat in range(4)]
    opportunities = np.zeros((WINDOW, PATHS, vertex_count))
    seats = []
    for player in view.players:
        seat = player.player_id
        homes = [b.vertex for b in view.buildings if b.owner == seat]
        ratios = maritime_ratios(board.ports, homes)
        distances = _distances(
            replace(view, player_id=seat), view.roads, min(MAX_ROADS, player.roads_left)
        )
        groups = [
            np.array(
                [v for v, d in distances.items() if d == roads and v not in excluded], dtype=int
            )
            for roads in range(MAX_ROADS + 1)
        ]
        production = board.pips[homes].sum(axis=0) if homes else np.zeros(5)
        quality = board.pips @ (_RESOURCE_WEIGHTS + 0.25 * (production < 4))
        for v, port in board.ports.items():
            improved = [
                i
                for i, r in enumerate(RESOURCES)
                if port.resource in (None, r) and ratios[i] > port.ratio
            ]
            quality[v] += min(3.0, sum(production[i] for i in improved) / 4)
        can_city = player.cities_left > 0 and any(
            b.owner == seat and b.level == 1 for b in view.buildings
        )
        seats.append((ratios, groups, np.exp(np.clip(0.22 * (quality - 8), -5, 4)), can_city))
    for offset, seat in enumerate(order):
        if offset:
            rolled = ROLLS[:PATHS, offset - 1]
            grants = income[:, rolled, :].copy()
            shortage = grants.sum(axis=0) > bank
            # A sole collecting player receives the remainder during a shortage.
            claimants = (grants > 0).sum(axis=0)
            grants = np.where(
                shortage, np.where(claimants == 1, np.minimum(grants, bank), 0), grants
            )
            bank = bank - grants.sum(axis=0)
            for q in range(4):
                hands[q] += grants[q]
        player = view.players[seat]
        if not player.settlements_left or (
            offset == 0
            and len(view.legal_actions) == 1
            and view.legal_actions[0].kind == "END_TURN"
        ):
            continue
        ratios, groups, quality, can_city = seats[seat]
        current = hands[seat]
        weights = opportunities[offset]
        for roads, vertices in enumerate(groups):
            if not len(vertices):
                continue
            payable = _affordable(current, SETTLEMENT_COST + roads * ROAD_COST, ratios, bank)
            weights[:, vertices] = payable[:, None] * quality[vertices] * np.exp(-1.35 * roads)
        # Higher-conversion hands still have competing cities and development cards.
        outside = (
            0.43
            + 0.9 * can_city * _affordable(current, (0, 0, 0, 2, 3), ratios, bank)
            + 0.50 * _affordable(current, (0, 0, 1, 1, 1), ratios, bank)
        )
        weights /= (outside + weights.sum(axis=1))[:, None]
    return order, opportunities


def predict(view, site, *, seat=None):
    """Predict the first exact/adjacent settlement, including the current and next seven turns.

    Each array is indexed by absolute player ID; seat selects the perspective for summary
    fields only. Open includes a game ending before anyone occupies the target or its neighbors.
    A deliberately END_TURN-only projected root skips the focal player's current opportunity.
    """
    if not 0 <= site < len(view.board.vertices) or site in settlement_exclusion(
        view.board, view.buildings
    ):
        raise ValueError("destination prediction requires an open settlement vertex")
    focal = view.player_id if seat is None else seat
    if focal not in range(4):
        raise ValueError("focal player must be an absolute seat")
    order, probabilities = _opportunities(view)
    neighbors = list(board_production(view.board).edges_by_neighbor[site])
    remaining = np.ones(PATHS)
    exact, adjacent = np.zeros(4), np.zeros(4)
    timing = []
    for offset, turn_seat in enumerate(order):
        p_exact = probabilities[offset, :, site]
        p_adjacent = probabilities[offset][:, neighbors].sum(axis=1)
        a, b = np.mean(remaining * p_exact), np.mean(remaining * p_adjacent)
        exact[turn_seat] += a
        adjacent[turn_seat] += b
        timing.append(float(a + b))
        remaining *= np.maximum(0, 1 - p_exact - p_adjacent)
    rivals = [q for q in range(4) if q != focal]
    other_exact, other_adjacent = float(exact[rivals].sum()), float(adjacent[rivals].sum())
    return {
        "exact": exact.tolist(),
        "adjacent": adjacent.tolist(),
        "open": float(remaining.mean()),
        "own_exact": float(exact[focal]),
        "own_adjacent": float(adjacent[focal]),
        "rival_exact": other_exact,
        "rival_adjacent": other_adjacent,
        "rival_first": other_exact + other_adjacent,
        "first_at_offset": timing,
    }
