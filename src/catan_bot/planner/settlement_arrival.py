"""Empirical timing of a paid road's named settlement under public-planner-v7."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Observation
from ..incoming_trade_risk import possible_trade_hands
from ..settlement_sites import connected_settlement_sites
from .destination_roads import _contest, _routes
from .monopoly_policy import _development_points, _unseen_development
from .public_turn_planner import _context_supported
from .road_plan_value import (
    HORIZON,
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    first_affordable,
    maritime_ratios,
)

_PATHS = np.arange(len(ROLLS))
_CITY_COST = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])

# Ridge fits on 237 named sites from 96 v7 games. The full model artifact is at
# docs/experiments/v7-improvements/roads/model.json, SHA256
# 18a144f46b87ba23c0cd4d654f75ef1ab121389101888b2a4aa2c5eaf283e97f.
_MEAN = np.array(
    [
        1.2742616033755274,
        0.9484440928270043,
        0.4564873417721519,
        3.2911392405063293,
        3.4894514767932487,
        2.0253164556962027,
        0.02531645569620253,
        2.5316455696202533,
    ]
)
_SD = np.array(
    [
        0.4555008176225527,
        0.16383152554552396,
        0.30242532789714116,
        1.271086103914942,
        1.5305932617379316,
        0.9761893130747121,
        0.18197349074133143,
        0.9787028749406421,
    ]
)
_TWO_TURNS = np.array(
    [
        -0.10985832629102363,
        -0.7141322602162874,
        -0.2514525539588363,
        0.6117884550547518,
        0.2034378819867052,
        -0.17320785239620864,
        0.23459755581449113,
        -0.15844671359762333,
        -0.0033480935004068066,
    ]
)
_ELEVEN_TURNS = np.array(
    [
        1.9451905192732877,
        -0.4560868915382296,
        0.02652594229595572,
        0.4229149375579944,
        0.10173416533624173,
        -0.4204116676621534,
        0.45660743101488505,
        -0.1782773098711589,
        -0.26617554986166597,
    ]
)


@dataclass(frozen=True)
class SettlementArrival:
    site: int
    route: tuple[int, ...]
    by_two_own_turns: float
    by_eleven_own_turns: float


def _income(view, board, buildings):
    by_roll = np.zeros_like(board.by_site_and_roll[0])
    for building in buildings:
        by_roll += building.level * board.by_site_and_roll[building.vertex]
    tile = view.board.tiles[view.robber_tile]
    if tile.number:
        blocked = view.board.tile_vertices[view.robber_tile]
        lost = sum(b.level for b in buildings if b.vertex in blocked)
        by_roll[tile.number, RESOURCES.index(tile.resource)] -= lost
    return _own_turn_income(by_roll)


def _rival_deadline(view, board, target):
    """First sampled rival settlement denial or game end, whichever comes sooner."""
    deadline = np.full(len(_PATHS), HORIZON)
    unseen = _unseen_development(view)
    denial_sites = {target, *board.edges_by_neighbor[target]}
    for rival in view.players:
        seat = rival.player_id
        if seat == view.player_id:
            continue
        hands = possible_trade_hands(view, seat)
        if not hands:
            return None
        buildings = [b for b in view.buildings if b.owner == seat]
        income = _income(view, board, buildings)
        ratios = maritime_ratios(board.ports, (b.vertex for b in buildings))
        # Stratify public hand support and hidden victory-point counts over fixed dice paths.
        ranks = ((_PATHS * 13 + 7 * seat) % len(_PATHS) + 0.5) / len(_PATHS)
        holdings = np.asarray(hands)[(ranks * len(hands)).astype(int), None, :] + income
        sites = set(connected_settlement_sites(view.board, view.buildings, view.roads, seat))
        first = np.full(len(_PATHS), HORIZON)
        if rival.settlements_left and sites:
            first = first_affordable(holdings, SETTLEMENT_COST, ratios)
            if sites & denial_sites:
                deadline = np.minimum(deadline, first)
        if rival.cities_left and any(b.level == 1 for b in buildings):
            first = np.minimum(first, first_affordable(holdings, _CITY_COST, ratios))
        points, probabilities = zip(
            *sorted(_development_points(view, rival, unseen).items()), strict=True
        )
        ranks = ((_PATHS * 19 + 5 * seat) % len(_PATHS) + 0.5) / len(_PATHS)
        hidden = np.asarray(points)[np.searchsorted(np.cumsum(probabilities), ranks)]
        missing = np.maximum(0, view.rules.victory_points - rival.victory_points - hidden)
        rate = max(0.25, float(income[:, -1, :].sum(axis=1).mean()) / (HORIZON - 1))
        # The original economic forecast charges 4.5 cards per point after the first recipe.
        finish = np.where(missing == 0, 0, first + np.ceil(4.5 * (missing - 1) / rate))
        deadline = np.minimum(deadline, finish.astype(int))
    return deadline


def _ordered_arrival(site, route, by_two, by_eleven):
    # Least-squares projection of two independent ridge forecasts onto nested deadlines.
    if by_two > by_eleven:
        by_two = by_eleven = (by_two + by_eleven) / 2.0
    return SettlementArrival(site, route, by_two, by_eleven)


def forecast_settlement_arrival(
    view: Observation,
    road: Action,
    *,
    site: int,
    route: Sequence[int],
    previous_sites: Collection[int] = (),
) -> SettlementArrival | None:
    """Chance of acquiring this exact site under ordinary v7 follow-through on a paid road.

    The current own turn counts as zero. The fit enrolled the first paid road for each
    distinct destination per game. A caller tracking projects can pass earlier nominated
    sites via previous_sites. Repeating a query is deterministic and consumes no history.
    Only standard four-player, post-roll positions with one or two remaining roads and
    2–6 own points have held-out coverage. Returns None outside the supported scope or
    when the public hand estimates do not supply any feasible hand for a rival.
    """
    route = tuple(route)
    if (
        not _context_supported(view)
        or view.rules != RulesConfig()
        or view.player_id not in range(4)
        or len(view.players) != 4
        or {p.player_id for p in view.players} != set(range(4))
        or len(view.development) != len(DEVELOPMENT_CARDS)
        or len(view.hand) != len(RESOURCES)
        or (len(view.board.tiles), len(view.board.vertices), len(view.board.edges)) != (19, 54, 72)
        or not 0 <= view.robber_tile < len(view.board.tiles)
        or not 2 <= view.own_victory_points <= 6
        or site in previous_sites
        or road.kind != "BUILD_ROAD"
        or road not in view.legal_actions
        or len(route) not in (1, 2)
        or route[0] != road.target
    ):
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    rival_points = max(p.victory_points for p in view.players if p.player_id != own.player_id)
    if not 2 <= rival_points <= 8 or not own.settlements_left or own.roads_left < len(route):
        return None
    if route not in _routes(view, len(route)).get(site, ()):
        return None

    board = board_production(view.board)
    deadline = _rival_deadline(view, board, site)
    if deadline is None:
        return None
    buildings = [b for b in view.buildings if b.owner == own.player_id]
    ratios = maritime_ratios(board.ports, (b.vertex for b in buildings))
    holdings = np.asarray(view.hand) + _income(view, board, buildings)
    arrival = first_affordable(holdings, SETTLEMENT_COST + len(route) * ROAD_COST, ratios)
    feasible = (arrival < HORIZON) & ((arrival == 0) | (arrival < deadline))
    distance, _ = _contest(view, [site]).get(site, (4, 0))
    connected = connected_settlement_sites(view.board, view.buildings, view.roads, own.player_id)
    features = np.array(
        [
            len(route),
            feasible.mean(),
            (feasible & (arrival <= 2)).mean(),
            view.own_victory_points,
            rival_points,
            distance,
            len(set(connected) - {site}),
            own.settlements_left,
        ]
    )
    standardized = (features - _MEAN) / _SD

    def probability(beta):
        logit = beta[0] + standardized @ beta[1:]
        return float(1.0 / (1.0 + np.exp(-np.clip(logit, -700, 700))))

    return _ordered_arrival(site, route, probability(_TWO_TURNS), probability(_ELEVEN_TURNS))
