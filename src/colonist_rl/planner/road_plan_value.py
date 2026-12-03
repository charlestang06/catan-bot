"""Public forecasts for the cost of reaching an expansion site and its next city."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..board import BoardSpec, Port
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Observation
from ..settlement_sites import connected_settlement_sites

HORIZON = 12
ROAD_COST = np.array(PUBLIC_BUILD_COSTS["BUILD_ROAD"])
SETTLEMENT_COST = np.array(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"])
_CITY_COST = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])
# Identical hypothetical dice for every alternative, independent of the real match.
ROLLS = np.random.default_rng(582104).integers(1, 7, (2, 32, 4 * HORIZON)).sum(axis=0)
_PATHS = np.arange(len(ROLLS))


@dataclass(frozen=True)
class SitePrice:
    """Expected settlement/city point-turns and feasibility of the first purchase."""

    score: float
    rival_can_preempt: bool
    settles_now: bool


@dataclass(frozen=True)
class BoardProduction:
    edges_by_neighbor: tuple[dict[int, int], ...]
    by_site_and_roll: np.ndarray
    pips: np.ndarray
    tiles_at_site: tuple[int, ...]
    ports: dict[int, Port]


@lru_cache(maxsize=64)
def board_production(board: BoardSpec) -> BoardProduction:
    links: tuple[dict[int, int], ...] = tuple({} for _ in board.vertices)
    for edge, (a, b) in enumerate(board.edges):
        links[a][b] = edge
        links[b][a] = edge
    production = np.zeros((len(links), 13, len(RESOURCES)), dtype=np.int16)
    faces = [0] * len(links)
    for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
        for vertex in vertices:
            faces[vertex] += 1
        if tile.number:
            production[list(vertices), tile.number, RESOURCES.index(tile.resource)] += 1
    weights = [6 - abs(7 - n) if 2 <= n <= 12 and n != 7 else 0 for n in range(13)]
    pips = np.einsum("vnr,n->vr", production, weights)
    ports = {site: port for port in board.ports for site in port.vertices}
    return BoardProduction(links, production, pips, tuple(faces), ports)


def maritime_ratios(ports: dict[int, Port], sites: Iterable[int]) -> np.ndarray:
    ratios = np.full(len(RESOURCES), 4)
    for site in sites:
        port = ports.get(site)
        if port:
            resource = slice(None) if port.resource is None else RESOURCES.index(port.resource)
            ratios[resource] = np.minimum(ratios[resource], port.ratio)
    return ratios


def first_affordable(holdings: np.ndarray, cost: np.ndarray, ratios: np.ndarray) -> np.ndarray:
    """Earliest own turn that can pay on each path, or HORIZON if never affordable."""
    balance = holdings - cost
    purchases = (np.maximum(balance, 0) // ratios).sum(axis=-1)
    missing = np.maximum(-balance, 0).sum(axis=-1)
    affordable = purchases >= missing
    return np.where(affordable.any(axis=1), affordable.argmax(axis=1), HORIZON)


def settlement_payment(holdings: np.ndarray, cost: np.ndarray, ratios: np.ndarray):
    """Price the full route and save the remaining hand on each affordable path."""
    first = first_affordable(holdings, cost, ratios)
    paid = np.zeros((len(holdings), len(RESOURCES)), dtype=int)
    for path in np.flatnonzero(first < HORIZON):
        balance = holdings[path, first[path]] - cost
        surplus = np.maximum(balance, 0)
        for _ in range(int(np.maximum(-balance, 0).sum())):
            donors = np.flatnonzero(surplus >= ratios)
            # At equal prices preserve city ingredients before surplus quantity and resource ID.
            donor = min(donors, key=lambda i: (ratios[i], i in (3, 4), -surplus[i], i))
            surplus[donor] -= ratios[donor]
        paid[path] = surplus
    return first, paid


def city_times(
    holdings: np.ndarray,
    target_income: np.ndarray,
    first: np.ndarray,
    paid: np.ndarray,
    ratios: np.ndarray,
) -> np.ndarray:
    """Earliest city using income earned after the new settlement was built."""
    index = np.minimum(first, HORIZON - 1)
    after = (
        paid[:, None, :]
        + holdings
        - holdings[_PATHS, index, None, :]
        + target_income
        - target_income[_PATHS, index, None, :]
    )
    after[np.arange(HORIZON)[None, :] < first[:, None]] = -100
    return first_affordable(after, _CITY_COST, ratios)


def _own_turn_income(production_by_roll: np.ndarray) -> np.ndarray:
    # The current player already rolled. The next own turn follows four more rolls.
    cumulative = np.cumsum(production_by_roll[ROLLS], axis=1)[:, 3:-1:4]
    return np.concatenate((np.zeros_like(cumulative[:, :1]), cumulative), axis=1)


def price_expansion_sites(
    view: Observation, sites: Iterable[int], *, roads_to_pay: int = 1
) -> dict[int, SitePrice]:
    """Compare named sites at a live post-roll decision using only this seat's cards.

    A route pays for all remaining roads and the settlement before collecting site
    income or using its port. For an already-connected site pass roads_to_pay=0.
    """
    targets = tuple(dict.fromkeys(sites))
    if not targets:
        return {}
    if roads_to_pay < 0:
        raise ValueError("remaining road count must be nonnegative")
    board = board_production(view.board)
    owned = [building for building in view.buildings if building.owner == view.player_id]
    homes = [building.vertex for building in owned]
    production = np.zeros_like(board.by_site_and_roll[0])
    for building in owned:
        production += building.level * board.by_site_and_roll[building.vertex]
    holdings = np.asarray(view.hand) + _own_turn_income(production)
    ratios = maritime_ratios(board.ports, homes)
    first, paid = settlement_payment(holdings, SETTLEMENT_COST + roads_to_pay * ROAD_COST, ratios)
    settles_now = bool(first[0] == 0)
    threatened = set()
    if not settles_now:
        for rival in view.players:
            if (
                rival.player_id == view.player_id
                or not rival.settlements_left
                or rival.resource_count < 4
            ):
                continue
            for site in connected_settlement_sites(
                view.board, view.buildings, view.roads, rival.player_id
            ):
                threatened.add(site)
                threatened.update(board.edges_by_neighbor[site])
    result = {}
    for site in targets:
        income = _own_turn_income(board.by_site_and_roll[site])
        new_ratios = maritime_ratios(board.ports, (*homes, site))
        city = city_times(holdings, income, first, paid, new_ratios)
        score = float((2 * HORIZON - first - city).mean())
        result[site] = SitePrice(score, site in threatened, settles_now)
    return result
