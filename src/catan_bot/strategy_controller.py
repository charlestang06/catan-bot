"""Public opening goal selector and exact-menu strategy portfolios for corrected Catan."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .board import RulesConfig
from .consequences import PUBLIC_BUILD_COSTS
from .contracts import RESOURCES, Action, Observation
from .public_turn_planner import PublicTurnPlannerPolicy, _context_supported, _PublicContract
from .race_to_ten import _PublicRace, _trail_length
from .settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

PORTFOLIOS = ("production", "expansion", "finish")
_RANKS = {
    # City, settlement, development, and expansion road priorities.
    "production": (56, 44, 38, 28),
    "expansion": (47, 57, 31, 40),
    "finish": (48, 44, 45, 27),
}
_PRODUCTION_WEIGHTS = {
    "production": (1, 1, 1, 1.25, 1.35),
    "expansion": (1.20, 1.20, 1, 1.10, 1),
    "finish": (1, 1, 1.20, 1.25, 1.20),
}
_DEVELOPMENT = "BUY_DEVELOPMENT_CARD"


@dataclass(frozen=True)
class OpeningGeometry:
    """Two publicly observed, bounded features at the focal player's first own turn."""

    production_edge: float
    expansion_access: float

    def vector(self) -> tuple[float, float, float]:
        return (1.0, self.production_edge, self.expansion_access)


@dataclass(frozen=True)
class LinearSelector:
    """Select a portfolio from two opening features and an intercept per arm."""

    weights: tuple[tuple[float, float, float], ...]

    def __post_init__(self):
        if len(self.weights) != len(PORTFOLIOS) or any(
            len(row) != 3 or any(not math.isfinite(v) or abs(v) > 2 for v in row)
            for row in self.weights
        ):
            raise ValueError("selector requires three rows of three finite coefficients in [-2, 2]")
        object.__setattr__(self, "weights", tuple(tuple(row) for row in self.weights))

    def select(self, opening: OpeningGeometry) -> str:
        return max(
            zip(PORTFOLIOS, self.weights, strict=True),
            key=lambda arm: sum(w * x for w, x in zip(arm[1], opening.vector(), strict=True)),
        )[0]


@dataclass(frozen=True)
class StrategyMemory:
    opening: OpeningGeometry
    portfolio: str


def _vertex_pips(view: Observation, *, suppress_robber: bool) -> list[list[int]]:
    result = [[0] * len(RESOURCES) for _ in view.board.vertices]
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if not tile.number or (suppress_robber and tile.id == view.robber_tile):
            continue
        index = RESOURCES.index(tile.resource)
        for vertex in vertices:
            result[vertex][index] += 6 - abs(7 - tile.number)
    return result


def _port_gains(view: Observation, production: list[int]) -> dict[int, float]:
    """Value a new rate relative to the ports already controlled."""
    owned = {b.vertex for b in view.buildings if b.owner == view.player_id}
    rates = [4] * len(RESOURCES)
    ports = [
        (
            port,
            range(len(RESOURCES)) if port.resource is None else (RESOURCES.index(port.resource),),
        )
        for port in view.board.ports
    ]
    for port, resources in ports:
        if owned.intersection(port.vertices):
            for index in resources:
                rates[index] = min(rates[index], port.ratio)
    gains: dict[int, float] = {}
    for port, resources in ports:
        gain = sum(
            max(0, rates[index] - port.ratio) * min(production[index], 10) / 5
            for index in resources
        )
        for vertex in port.vertices:
            gains[vertex] = max(gains.get(vertex, 0.0), gain)
    return gains


def _network(view: Observation, site_quality: list[float]):
    board, buildings, roads, actor = view.board, view.buildings, view.roads, view.player_id
    legal_sites = connected_settlement_sites(board, buildings, roads, actor)
    excluded = settlement_exclusion(board, buildings)
    existing = set(legal_sites)
    first_edges = connectable_road_edges(board, buildings, roads, actor)
    occupied = {road.edge for road in roads}
    enemies = {building.vertex for building in buildings if building.owner != actor}
    network = {v for road in roads if road.owner == actor for v in board.edges[road.edge]}
    network.update(b.vertex for b in buildings if b.owner == actor)

    neighbors: list[list[int]] = [[] for _ in board.vertices]
    for index, (a, b) in enumerate(board.edges):
        if index not in occupied:
            neighbors[a].append(b)
            neighbors[b].append(a)

    frontier = {}
    for edge in first_edges:
        a, b = board.edges[edge]
        reached = {a, b} - network
        direct = max((site_quality[v] for v in reached if v not in excluded), default=0.0)
        # An opponent building is an endpoint, never a through vertex.
        following = max(
            (
                site_quality[v]
                for endpoint in reached - enemies
                for v in neighbors[endpoint]
                if v not in excluded and v not in existing and v not in (a, b)
            ),
            default=0.0,
        )
        frontier[edge] = (direct, following)
    return legal_sites, frontier


def _production(view, pips):
    return [
        sum(b.level * pips[b.vertex][i] for b in view.buildings if b.owner == view.player_id)
        for i in range(len(RESOURCES))
    ]


def opening_geometry(view: Observation) -> OpeningGeometry:
    pips = _vertex_pips(view, suppress_robber=False)
    production = _production(view, pips)
    wood, brick, _, wheat, ore = production
    balance = min(1.5 * wheat, ore) - min(wood, brick)
    ports = _port_gains(view, production)
    quality = [sum(p) + ports.get(vertex, 0.0) for vertex, p in enumerate(pips)]
    sites, frontier = _network(view, quality)
    access = max(
        max((quality[v] for v in sites), default=0.0),
        max((direct for direct, _ in frontier.values()), default=0.0),
    )
    return OpeningGeometry(max(-1, min(1, balance / 8)), max(-1, min(1, (access - 8) / 6)))


def _immediate_win(view: Observation) -> Action | None:
    if view.own_victory_points < view.rules.victory_points - 3 or not any(
        a.kind in ("BUILD_ROAD", "BUILD_CITY", "BUILD_SETTLEMENT", "PLAY_KNIGHT_CARD")
        for a in view.legal_actions
    ):
        return None
    try:
        guaranteed = _PublicRace(view).guaranteed_root()
    except _PublicContract:
        return None
    return guaranteed[0] if guaranteed else None


def _road_award_ranks(view: Observation, roads, own) -> dict[int, float]:
    if own.has_longest_road or not own.roads_left:
        return {}
    board = view.board
    owned = tuple(board.edges[r.edge] for r in view.roads if r.owner == view.player_id)
    target = max(
        5,
        1 + max(p.longest_road for p in view.players if p.player_id != view.player_id),
    )
    if len(owned) + 1 < target - 1 or own.longest_road + 2 < target:
        return {}
    blockers = frozenset(b.vertex for b in view.buildings if b.owner != view.player_id)
    scores = {}
    for edge in roads:
        length = _trail_length((*owned, board.edges[edge]), blockers)
        if length > own.longest_road and length >= target - 1:
            scores[edge] = 60 if length >= target else 51
    return scores


def _missing(hand, cost) -> int:
    return sum(max(0, need - held) for need, held in zip(cost, hand, strict=True))


def _choose_economic(view: Observation, goal: str) -> Action:
    own = next(p for p in view.players if p.player_id == view.player_id)
    pips = _vertex_pips(view, suppress_robber=True)
    production = _production(view, pips)
    ports = _port_gains(view, production)
    weights = _PRODUCTION_WEIGHTS[goal]
    harvest = [sum(w * p for w, p in zip(weights, row, strict=True)) for row in pips]
    quality = [
        value + (2 if goal == "expansion" else 0.5) * ports.get(v, 0.0)
        for v, value in enumerate(harvest)
    ]
    sites, frontier = _network(view, quality)
    city_rank, settlement_rank, dev_rank, road_rank = _RANKS[goal]
    cities = [b.vertex for b in view.buildings if b.owner == view.player_id and b.level == 1]
    city_scores = {v: city_rank + 0.2 * harvest[v] for v in cities} if own.cities_left else {}
    settlement_scores = (
        {v: settlement_rank + 0.2 * quality[v] for v in sites} if own.settlements_left else {}
    )

    road_awards = _road_award_ranks(view, frontier, own) if goal == "finish" else {}
    best_access = max((quality[v] for v in sites), default=0)
    road_scores = {}
    for edge, (direct, following) in frontier.items():
        rank = road_awards.get(edge, 0)
        if own.settlements_left:
            access = max(direct, 0.65 * following)
            if access >= max(4, best_access + 0.5):
                rank = max(rank, road_rank + 0.5 * access + (3 if direct else 0))
        if rank and own.roads_left:
            road_scores[edge] = rank

    army = next((p.played_knights for p in view.players if p.has_largest_army), 2)
    if goal == "finish" and not own.has_largest_army and own.played_knights + 2 >= army:
        dev_rank += 6
    # Public events reveal draws without revealing which card was drawn.
    deck_has_cards = sum(e.kind == _DEVELOPMENT for e in view.events) < sum(
        view.rules.development_cards
    )
    if view.development_cards_remaining is not None:
        deck_has_cards = view.development_cards_remaining > 0
    by_kind = {
        "BUILD_CITY": city_scores,
        "BUILD_SETTLEMENT": settlement_scores,
        "BUILD_ROAD": road_scores,
        _DEVELOPMENT: {None: dev_rank} if deck_has_cards else {},
    }
    targets = [
        (max(scores.values()), PUBLIC_BUILD_COSTS[kind])
        for kind, scores in by_kind.items()
        if scores
    ]

    def rank(action: Action) -> float:
        if action.kind != "MARITIME_TRADE":
            return by_kind.get(action.kind, {}).get(action.target, 0)
        after = tuple(
            h - g + r for h, g, r in zip(view.hand, action.give, action.receive, strict=True)
        )
        return max(
            (
                priority - 3 - 14 * after_gap
                for priority, cost in targets
                if (after_gap := _missing(after, cost)) < _missing(view.hand, cost)
                and after_gap <= 1
            ),
            default=-1,
        )

    end = next(a for a in view.legal_actions if a.kind == "END_TURN")
    score, best = max(((rank(a), a) for a in view.legal_actions), key=lambda pair: pair[0])
    return best if score > 0 else end


class StrategyPolicy:
    """Evaluator-compatible actor whose opening selection lives in per-game memory."""

    def __init__(self, goal: str | LinearSelector):
        if not isinstance(goal, LinearSelector) and goal not in PORTFOLIOS:
            raise ValueError("unknown strategy portfolio")
        self.goal = goal
        self.parent = PublicTurnPlannerPolicy()

    def eval(self):
        return self

    def modules(self):
        return ()

    def propose(self, view: Observation) -> None:
        return None

    def act(self, view: Observation, memory=None, *, deterministic=True):
        if view.rules != RulesConfig.standard() or view.context.kind not in ("TURN", "PLAY_TURN"):
            action = (
                view.legal_actions[0] if len(view.legal_actions) == 1 else self.parent.act(view)
            )
            return action, memory
        if memory is None:
            start = opening_geometry(view)
            portfolio = (
                self.goal.select(start) if isinstance(self.goal, LinearSelector) else self.goal
            )
            memory = StrategyMemory(start, portfolio)
        if len(view.legal_actions) == 1:
            return view.legal_actions[0], memory
        if (win := _immediate_win(view)) is not None:
            return win, memory
        in_turn = view.context.actor == view.context.turn_owner == view.player_id
        if in_turn and memory.portfolio == "finish":
            own = next(p for p in view.players if p.player_id == view.player_id)
            if not own.has_largest_army:
                for action in view.legal_actions:
                    if action.kind == "PLAY_KNIGHT_CARD":
                        return action, memory
        if (
            not _context_supported(view)
            or not any(a.kind == "END_TURN" for a in view.legal_actions)
            or any(a.kind.startswith("PLAY_") for a in view.legal_actions)
        ):
            return self.parent.act(view), memory
        return _choose_economic(view, memory.portfolio), memory
