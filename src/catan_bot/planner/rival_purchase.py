"""Estimate a rival's next paid purchase from the observing player's public position."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..board import BoardSpec
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, ZERO, Observation, ResourceVector, resource_vector
from ..incoming_trade_risk import _bounded_hands
from ..public_round_forecast import DICE_WEIGHTS, _public_roll_demands
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from .race_to_ten import _trail_length
from .road_plan_value import board_production, maritime_ratios

_ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_SITE = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_CITY = PUBLIC_BUILD_COSTS["BUILD_CITY"]
_CARD = PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]
_ROAD_SITE = tuple(a + b for a, b in zip(_ROAD, _SITE, strict=True))
_MAX_HANDS = 24


@dataclass(frozen=True)
class RivalPurchaseForecast:
    """Shares on paired public hand and income scenarios, before any hidden card play."""

    support: int
    purchases: tuple[tuple[str, int | None, float], ...]
    settlements: tuple[tuple[int, float], ...]
    expected_points: float
    closed_sites: frozenset[int] = frozenset()

    def probability(self, kind: str, target: int | None = None) -> float:
        """First purchase after any bank exchanges, summed over targets if omitted."""
        return sum(p for k, v, p in self.purchases if k == kind and (target is None or target == v))

    def closure_probability(self, board: BoardSpec, site: int) -> float:
        """Exact or adjacent settlement, including a fully payable one-road extension."""
        if site in self.closed_sites:
            return 0.0
        neighbors = board_production(board).edges_by_neighbor[site]
        return sum(p for v, p in self.settlements if v == site or v in neighbors)


@lru_cache(maxsize=2048)
def _sample_hands(lower, upper, size):
    rows = _bounded_hands(lower, upper, size)
    if len(rows) <= _MAX_HANDS:
        return rows
    return tuple(rows[(2 * n + 1) * len(rows) // (2 * _MAX_HANDS)] for n in range(_MAX_HANDS))


def _hands(view, seat, required):
    beliefs = {b.player_id: b for b in view.beliefs}
    player = next(p for p in view.players if p.player_id == seat)
    belief = beliefs.get(seat)
    lower = list(map(max, required, belief.lower if belief else ZERO))
    upper = list(belief.upper if belief else (player.resource_count,) * 5)
    others = [p for p in view.players if p.player_id not in (view.player_id, seat)]
    for i, supply in enumerate(view.rules.bank_resources):
        available = supply - view.hand[i] - (view.bank[i] if view.bank is not None else 0)
        floors = sum(beliefs[p.player_id].lower[i] for p in others if p.player_id in beliefs)
        upper[i] = min(upper[i], available - floors)
        if view.bank is not None:
            ceilings = sum(
                min(p.resource_count, beliefs[p.player_id].upper[i])
                if p.player_id in beliefs
                else p.resource_count
                for p in others
            )
            lower[i] = max(lower[i], available - ceilings)
    return _sample_hands(tuple(lower), tuple(upper), player.resource_count)


@lru_cache(maxsize=8)
def _roll_faces(rolls):
    # Every column contains the exact 2d6 marginal. Later rolls are stratified,
    # with the same paths for all branches, independently of the actual game.
    faces = np.repeat(np.arange(11), DICE_WEIGHTS)
    rng = np.random.default_rng(752139)
    return tuple(rng.permutation(faces) for _ in range(rolls))


@lru_cache(maxsize=256)
def _income(board, buildings, robber, seat, seats, bank, rolls):
    if not rolls:
        return np.zeros((1, 5), dtype=int), np.asarray([bank]), np.ones(1)
    total_and_own = np.asarray(_public_roll_demands(board, buildings, robber, seat))
    totals = total_and_own[:, 0, :]
    recipient_count = sum(
        np.asarray(_public_roll_demands(board, buildings, robber, other))[:, 1, :] > 0
        for other in seats
    )
    stock = np.tile(bank, (36, 1))
    received = np.zeros_like(stock)
    for faces in _roll_faces(rolls):
        demand = totals[faces]
        # One collecting player gets the balance in a bank shortage. Multiple get zero.
        paid = np.where(
            (demand <= stock) | (recipient_count[faces] == 1), np.minimum(demand, stock), 0
        )
        received += np.minimum(paid, total_and_own[faces, 1, :])
        stock -= paid
    rows, counts = np.unique(np.column_stack((received, stock)), axis=0, return_counts=True)
    return rows[:, :5], rows[:, 5:], counts / 36


@dataclass(frozen=True)
class _Purchase:
    kind: str
    target: int | None
    site: int | None
    points: int
    weight: float


def _deck_available(view):
    if view.development_cards_remaining is not None:
        return view.development_cards_remaining > 0
    played = {
        e.sequence
        for e in view.events
        if e.kind in ("PLAY_MONOPOLY", "PLAY_YEAR_OF_PLENTY", "PLAY_ROAD_BUILDING")
    }
    held_and_used = sum(p.development_count + p.played_knights for p in view.players) + len(played)
    purchases = {e.sequence for e in view.events if e.kind == "BUY_DEVELOPMENT_CARD"}
    return max(held_and_used, len(purchases)) < sum(view.rules.development_cards)


@lru_cache(maxsize=48)
def _menu(view, seat):
    board = view.board
    player = next(p for p in view.players if p.player_id == seat)
    homes = [b for b in view.buildings if b.owner == seat]
    geom = board_production(board)
    ratios = maritime_ratios(geom.ports, [b.vertex for b in homes])
    production = sum((geom.pips[b.vertex] * b.level for b in homes), np.zeros(5))
    site_scores = geom.pips @ (1 + 0.3 * (production < 4))
    for v, port in geom.ports.items():
        improved = (ratios > port.ratio) & (
            np.ones(5, dtype=bool)
            if port.resource is None
            else np.array([r == port.resource for r in RESOURCES])
        )
        if improved.any():
            site_scores[v] += 1 + min(3, production[improved].sum() / 4)
    # A fully funded buyer can preempt a contested site now. A rival who must
    # save for a missing resource risks losing it and may buy a card or city instead.
    exposed = set()
    other_players = [p for p in view.players if p.player_id != seat]
    for other in other_players:
        if other.settlements_left:
            for v in connected_settlement_sites(board, view.buildings, view.roads, other.player_id):
                exposed.add(v)
                exposed.update(geom.edges_by_neighbor[v])
    direct = (
        set(connected_settlement_sites(board, view.buildings, view.roads, seat))
        if player.settlements_left
        else set()
    )
    excluded = settlement_exclusion(board, view.buildings)
    edges = (
        connectable_road_edges(board, view.buildings, view.roads, seat) if player.roads_left else ()
    )
    owned = tuple(board.edges[r.edge] for r in view.roads if r.owner == seat)
    blockers = frozenset(b.vertex for b in view.buildings if b.owner != seat)
    award_length = max(5, 1 + max((p.longest_road for p in other_players), default=0))
    award_possible = not player.has_longest_road and len(owned) + 1 >= award_length
    groups = {}
    if direct:
        groups[_SITE] = tuple(
            _Purchase(
                "BUILD_SETTLEMENT",
                v,
                v,
                1,
                (2.4 + site_scores[v] / 3) * (1.25 if v in exposed else 1),
            )
            for v in sorted(direct)
        )
    if player.cities_left:
        groups[_CITY] = tuple(
            _Purchase("BUILD_CITY", b.vertex, None, 1, 3.0 + site_scores[b.vertex] / 3)
            for b in homes
            if b.level == 1
        )
    if _deck_available(view):
        groups[_CARD] = (_Purchase("BUY_DEVELOPMENT_CARD", None, None, 0, 1.25),)
    roads, extensions = [], []
    for e in edges:
        award = 2 * int(
            award_possible and _trail_length((*owned, board.edges[e]), blockers) >= award_length
        )
        sites = [
            v
            for v in board.edges[e]
            if player.settlements_left and v not in excluded and v not in direct
        ]
        value = max((site_scores[v] for v in sites), default=0)
        roads.append(_Purchase("BUILD_ROAD", e, None, award, (5.0 if award else 0.25) + value / 32))
        if award >= view.rules.victory_points - player.victory_points:
            continue
        for v in sites:
            extensions.append(
                _Purchase(
                    "BUILD_ROAD",
                    e,
                    v,
                    award + 1,
                    (2.3 + site_scores[v] / 3) * (1.2 if v in exposed else 1),
                )
            )
    groups[_ROAD] = tuple(roads)
    groups[_ROAD_SITE] = tuple(extensions)
    # Saving competes with a payable development card, particularly at a safe
    # productive site. The opportunity only enters when one extra resource could fund it.
    hold_value = max((1.3 + site_scores[v] / 7 for v in direct if v not in exposed), default=0.0)
    return (
        {cost: options for cost, options in groups.items() if options},
        ratios,
        hold_value,
        excluded,
    )


def forecast_rival_purchase(
    view: Observation,
    seat: int,
    *,
    give: ResourceVector = ZERO,
    receive: ResourceVector = ZERO,
    required: ResourceVector = ZERO,
    rolls: int = 0,
) -> RivalPurchaseForecast:
    """Forecast the rival's next purchase from one real or projected focal view.

    Give and receive are from the rival's perspective. Set required to an
    offer's disclosed payment on both branches to compare the same possible
    pretrade hands. Rolls count productions before the decision; zero evaluates
    the present post-roll hand. A seven earns no production. Future steals,
    discards, domestic offers and hidden development plays are unmodeled.
    Expected points includes a funded settlement following one extension road.
    """
    if seat == view.player_id or not any(p.player_id == seat for p in view.players):
        raise ValueError("a rival seat must belong to another player at the table")
    if type(rolls) is not int or not 0 <= rolls <= len(view.players):
        raise ValueError("rolls must be within one table round")
    give, receive, required = map(resource_vector, (give, receive, required))
    hands = _hands(view, seat, tuple(map(max, required, give)))
    if not hands:
        return RivalPurchaseForecast(0, (), (), 0.0)
    groups, ratios, hold_value, excluded = _menu(view, seat)
    income, bank, weights = _income(
        view.board,
        view.buildings,
        view.robber_tile,
        seat,
        tuple(p.player_id for p in view.players),
        view.bank if view.bank is not None else view.rules.bank_resources,
        rolls,
    )
    budgets = np.asarray(hands)[:, None, :] - give + np.asarray(receive) + income
    scores = []
    wins = []
    points_needed = view.rules.victory_points - next(
        p.victory_points for p in view.players if p.player_id == seat
    )
    hold = np.full(budgets.shape[:2], 0.30)
    for cost, options in groups.items():
        balance = budgets - cost
        deficit = np.maximum(-balance, 0)
        missing = deficit.sum(axis=-1)
        credits = (np.maximum(balance, 0) // ratios).sum(axis=-1)
        available = (deficit <= bank).all(axis=-1)
        can_pay = available & (missing <= credits)
        financing = can_pay * 0.72**missing
        if cost == _SITE and hold_value:
            # One missing resource could be collected directly even at an empty bank.
            hold += hold_value * (
                ~can_pay
                & (np.maximum(deficit - bank, 0).sum(axis=-1) <= 1)
                & (missing - credits <= 1)
            )
        strength = np.array([o.weight for o in options])
        # Several interchangeable roads or cities should not outweigh one high-value site by count.
        strength *= strength.max() / strength.sum()
        scores.extend(s * financing for s in strength)
        wins.extend(o.points >= points_needed for o in options)
    options = [o for group in groups.values() for o in group] + [
        _Purchase("END_TURN", None, None, 0, 0)
    ]
    scores.append(hold)
    wins.append(False)
    scores = np.stack(scores)
    winning = np.asarray(wins)
    if winning.any():
        has_win = scores[winning].sum(axis=0) > 0
        scores[~winning] *= ~has_win
    total = scores.sum(axis=0)
    mass = ((scores / total) * weights).sum(axis=(1, 2)) / len(hands)
    purchases, settlements = Counter(), Counter()
    points = 0.0
    for option, probability in zip(options, mass, strict=True):
        if probability:
            purchases[option.kind, option.target] += float(probability)
            if option.site is not None:
                settlements[option.site] += float(probability)
            points += probability * option.points
    return RivalPurchaseForecast(
        len(hands),
        tuple((k, t, p) for (k, t), p in purchases.items()),
        tuple(sorted(settlements.items())),
        float(points),
        excluded,
    )
