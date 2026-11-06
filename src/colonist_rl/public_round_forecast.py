"""Public fixed-board production option for a bank-trade versus END experiment.

The four-roll model is a proxy. It never samples future hidden state or treats
projected actions as certified future menus.
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from .consequences import PUBLIC_BUILD_COSTS
from .contracts import RESOURCES, Observation, ResourceVector
from .public_turn_planner import ProjectedTurn, _PublicContract, _Shape

DICE_WEIGHTS = (1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1)
TOTAL_ROLL_WEIGHT = 36**4
_POINT_KINDS = ("BUILD_CITY", "BUILD_SETTLEMENT")


@lru_cache(maxsize=1024)
def _public_roll_demands(
    board, buildings, robber_tile: int, player_id: int
) -> tuple[tuple[ResourceVector, ResourceVector], ...]:
    """Return total and own demand for each dice total from immutable public facts."""
    totals = [[0] * 5 for _ in range(11)]
    own = [[0] * 5 for _ in range(11)]
    by_vertex = {building.vertex: building for building in buildings}
    for tile_index, (tile, vertices) in enumerate(zip(board.tiles, board.tile_vertices)):
        if (
            tile_index == robber_tile
            or tile.number == 0
            or tile.resource not in RESOURCES
        ):
            continue
        number_index = tile.number - 2
        resource_index = RESOURCES.index(tile.resource)
        for vertex in vertices:
            building = by_vertex.get(vertex)
            if building is None:
                continue
            totals[number_index][resource_index] += building.level
            if building.owner == player_id:
                own[number_index][resource_index] += building.level
    return tuple(
        (tuple(total), tuple(player))
        for total, player in zip(totals, own)
    )


def _point_recipes(state: ProjectedTurn, shape: _Shape) -> tuple[ResourceVector, ...]:
    recipes = []
    if state.cities_left > 0 and shape.cities:
        recipes.append(PUBLIC_BUILD_COSTS["BUILD_CITY"])
    if state.settlements_left > 0 and shape.sites:
        recipes.append(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])
    return tuple(recipes)


@lru_cache(maxsize=4096)
def _point_mass(
    demands: tuple[tuple[ResourceVector, ResourceVector], ...],
    recipes: tuple[ResourceVector, ...],
    hand: ResourceVector,
    bank: ResourceVector,
) -> int:
    caps = tuple(max(cost[i] for cost in recipes) for i in range(5))
    capped_hand = tuple(min(held, cap) for held, cap in zip(hand, caps))
    if any(all(held >= cost for held, cost in zip(capped_hand, recipe)) for recipe in recipes):
        return TOTAL_ROLL_WEIGHT
    states = {(capped_hand, bank): 1}
    for _ in range(4):
        following = defaultdict(int)
        for (held, stock), mass in states.items():
            for index, roll_weight in enumerate(DICE_WEIGHTS):
                if index == 5:  # Seven: no production in the fixed-board proxy.
                    following[(held, stock)] += mass * roll_weight
                    continue
                total, own = demands[index]
                paid = tuple(stock[i] >= total[i] for i in range(5))
                next_stock = tuple(
                    stock[i] - total[i] if paid[i] else stock[i] for i in range(5)
                )
                next_hand = tuple(
                    min(caps[i], held[i] + own[i]) if paid[i] else held[i]
                    for i in range(5)
                )
                following[(next_hand, next_stock)] += mass * roll_weight
        states = following
    return sum(
        mass
        for (held, _), mass in states.items()
        if any(all(held[i] >= cost[i] for i in range(5)) for cost in recipes)
    )


def point_affordability_mass(
    view: Observation,
    state: ProjectedTurn,
    shape: _Shape,
    bank: ResourceVector,
) -> int:
    """Weighted exact four-roll mass for a current fixed-geometry point recipe."""
    if len(bank) != 5 or any(type(n) is not int or n < 0 for n in bank):
        raise ValueError("bank endpoint must be five nonnegative counts")
    recipes = _point_recipes(state, shape)
    if not recipes:
        return 0
    demands = _public_roll_demands(
        view.board, state.buildings, view.robber_tile, view.player_id
    )
    return _point_mass(demands, recipes, state.hand, bank)


def public_bank_bounds(
    view: Observation,
    initial: ProjectedTurn,
) -> tuple[ResourceVector, ResourceVector]:
    """Intersect planner bank bounds with player-visible belief intervals."""
    lower, upper = initial.bank_lower, initial.bank_upper
    if not view.beliefs:
        return lower, upper
    summaries = {belief.player_id: belief for belief in view.beliefs}
    if len(summaries) != len(view.beliefs):
        raise _PublicContract("duplicate belief summaries")
    if set(summaries) != {player.player_id for player in view.players}:
        return lower, upper
    for player in view.players:
        belief = summaries[player.player_id]
        if (
            len(belief.lower) != 5
            or len(belief.upper) != 5
            or any(
                type(lo) is not int
                or type(hi) is not int
                or not 0 <= lo <= hi <= player.resource_count
                for lo, hi in zip(belief.lower, belief.upper)
            )
            or not sum(belief.lower) <= player.resource_count <= sum(belief.upper)
        ):
            raise _PublicContract("invalid public belief bounds")
    opponents = [
        summaries[player.player_id]
        for player in view.players
        if player.player_id != view.player_id
    ]
    bounds = []
    for i, supply in enumerate(view.rules.bank_resources):
        visible_free = supply - view.hand[i]
        lo = max(lower[i], visible_free - sum(b.upper[i] for b in opponents))
        hi = min(upper[i], visible_free - sum(b.lower[i] for b in opponents))
        if lo > hi:
            raise _PublicContract("belief/bank bounds disagree")
        bounds.append((lo, hi))
    return (
        tuple(pair[0] for pair in bounds),
        tuple(pair[1] for pair in bounds),
    )
