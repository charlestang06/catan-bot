"""Public strategy specialists and a matched-game opening win forecaster."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..board import BoardSpec, RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation, Road
from ..settlement_sites import connectable_road_edges
from ..strategy_controller import (
    _choose_economic,
    _immediate_win,
    _missing,
    _network,
    _port_gains,
    _vertex_pips,
)
from .public_turn_planner import PublicTurnPlannerPolicy, _context_supported

ARMS = ("raw", "expansion", "road", "knight_city")
FEATURE_NAMES = (
    "production",
    "road_resources",
    "city_resources",
    "development_resources",
    "settlement_resources",
    "joint_road",
    "joint_development",
    "port_supply",
    "settlement_access",
    "two_road_trail",
    "rival_road_resources",
    "rival_development_resources",
    "rival_two_road_trail",
)
RIDGE_PENALTY = 32.0
_DEVELOPMENT = "BUY_DEVELOPMENT_CARD"
_WEIGHTS = {
    "road": (1.3, 1.3, 0.95, 1.1, 1.05),
    "knight_city": (0.9, 0.9, 1.25, 1.5, 1.65),
}


def _longest_trail(edges: tuple[tuple[int, int], ...], blockers: frozenset[int]) -> int:
    """Compute across disjoint chains and through own, but never rival, buildings."""
    incident: dict[int, list[tuple[int, int]]] = {}
    for index, (a, b) in enumerate(edges):
        incident.setdefault(a, []).append((b, 1 << index))
        incident.setdefault(b, []).append((a, 1 << index))

    def walk(vertex: int, used: int) -> int:
        if used and vertex in blockers:
            return 0
        return max(
            (1 + walk(b, used | bit) for b, bit in incident[vertex] if not bit & used), default=0
        )

    return max((walk(v, 0) for v in incident), default=0)


@lru_cache(maxsize=2048)
def _road_options(
    board: BoardSpec,
    buildings: tuple[Building, ...],
    roads: tuple[Road, ...],
    player: int,
    stock: int,
) -> tuple[int, tuple[tuple[int, tuple[int, int]], ...]]:
    blockers = frozenset(b.vertex for b in buildings if b.owner != player)
    built = tuple(board.edges[r.edge] for r in roads if r.owner == player)
    current = _longest_trail(built, blockers)
    if stock == 0:
        return current, ()

    checked: dict[tuple[int, int], int] = {}
    rows = []
    for edge in connectable_road_edges(board, buildings, roads, player):
        after = (*built, board.edges[edge])
        first = _longest_trail(after, blockers)
        second = first
        if stock > 1:
            extended = (*roads, Road(edge, player))
            for following in connectable_road_edges(board, buildings, extended, player):
                key = min(edge, following), max(edge, following)
                if key not in checked:
                    checked[key] = _longest_trail((*after, board.edges[following]), blockers)
                second = max(second, checked[key])
        rows.append((edge, (first, second)))
    return current, tuple(rows)


def road_options(view: Observation) -> tuple[int, dict[int, tuple[int, int]]]:
    """Return current trail and best trail after each first road and optional second road."""
    own = next(p for p in view.players if p.player_id == view.player_id)
    current, paths = _road_options(
        view.board, view.buildings, view.roads, view.player_id, own.roads_left
    )
    return current, dict(paths)


def _port_ratios(view: Observation, player: int) -> tuple[int, ...]:
    owned = {b.vertex for b in view.buildings if b.owner == player}
    return tuple(
        min(
            (
                port.ratio
                for port in view.board.ports
                if port.resource in (None, resource) and owned.intersection(port.vertices)
            ),
            default=4,
        )
        for resource in RESOURCES
    )


def _owned_pips(view: Observation, pips: list[list[int]], player: int) -> tuple[int, ...]:
    return tuple(
        sum(b.level * pips[b.vertex][i] for b in view.buildings if b.owner == player)
        for i, _ in enumerate(RESOURCES)
    )


def _joint_production(view: Observation, resources: tuple[str, ...]) -> int:
    """Roll pips for getting two or more distinct recipe resources on the same roll."""
    occupied = {b.vertex for b in view.buildings if b.owner == view.player_id}
    by_roll: dict[int, set[str]] = {}
    for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
        if tile.number and tile.resource in resources and occupied.intersection(vertices):
            by_roll.setdefault(tile.number, set()).add(tile.resource)
    return sum(6 - abs(7 - roll) for roll, kinds in by_roll.items() if len(kinds) >= 2)


def opening_features(view: Observation) -> tuple[float, ...]:
    """Describe the completed public setup, without hand identities, events, or future rolls."""
    pips = _vertex_pips(view, suppress_robber=False)
    wood, brick, sheep, wheat, ore = production = _owned_pips(view, pips, view.player_id)
    ratios = _port_ratios(view, view.player_id)
    port_gains = _port_gains(view, production)
    qualities = [sum(row) + port_gains.get(v, 0) for v, row in enumerate(pips)]
    sites, frontier = _network(view, qualities)
    best_site = max(
        max((qualities[v] for v in sites), default=0.0),
        max(
            (max(direct, 0.65 * following) for direct, following in frontier.values()), default=0.0
        ),
    )
    best_trails = {}
    nominal = {}
    for player in view.players:
        actor = player.player_id
        current, paths = _road_options(
            view.board, view.buildings, view.roads, actor, player.roads_left
        )
        best_trails[actor] = max((second for _, (_, second) in paths), default=current)
        nominal[actor] = _owned_pips(view, pips, actor)
    rivals = [p for p in nominal if p != view.player_id]
    return tuple(
        float(value)
        for value in (
            sum(production),
            min(wood, brick),
            min(wheat / 2, ore / 3),
            min(sheep, wheat, ore),
            min(wood, brick, sheep, wheat),
            _joint_production(view, ("WOOD", "BRICK")),
            _joint_production(view, ("SHEEP", "WHEAT", "ORE")),
            sum(pip * (4 - ratio) for pip, ratio in zip(production, ratios, strict=True)),
            best_site,
            best_trails[view.player_id],
            max(min(*nominal[p][:2]) for p in rivals),
            max(min(nominal[p][2:]) for p in rivals),
            max(best_trails[p] for p in rivals),
        )
    )


@dataclass(frozen=True)
class OpeningSelector:
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    intercept: tuple[float, ...]
    coefficients: tuple[tuple[float, ...], ...]

    def forecast(self, features: tuple[float, ...]) -> tuple[float, ...]:
        normalized = tuple(
            (x - center) / scale
            for x, center, scale in zip(features, self.mean, self.scale, strict=True)
        )
        return tuple(
            bias + sum(w * x for w, x in zip(weights, normalized, strict=True))
            for bias, weights in zip(self.intercept, self.coefficients, strict=True)
        )

    def select(self, features: tuple[float, ...]) -> str:
        return max(zip(self.forecast(features), ARMS, strict=True), key=lambda arm: arm[0])[1]


def fit_opening_selector(openings, wins) -> OpeningSelector:
    """Use all arms' win/loss outcomes on each matched opening, with shared feature scaling."""
    x = np.asarray(openings, dtype=float)
    y = np.asarray(wins, dtype=float)
    if (
        x.ndim != 2
        or x.shape[1:] != (len(FEATURE_NAMES),)
        or not len(x)
        or not np.all(np.isfinite(x))
        or y.shape != (len(x), len(ARMS))
        or not np.all(np.isin(y, (0.0, 1.0)))
    ):
        raise ValueError("opening fit requires a finite feature vector and every arm's win label")
    mean, scale, intercept = x.mean(axis=0), x.std(axis=0), y.mean(axis=0)
    scale = np.where(scale > 0, scale, 1.0)
    z = (x - mean) / scale
    weights = np.linalg.solve(z.T @ z + RIDGE_PENALTY * np.eye(z.shape[1]), z.T @ (y - intercept))
    return OpeningSelector(
        tuple(mean.tolist()),
        tuple(scale.tolist()),
        tuple(intercept.tolist()),
        tuple(tuple(row) for row in weights.T.tolist()),
    )


def _award_roads(view: Observation, own, rivals) -> dict[int, float]:
    rival_length = max(p.longest_road for p in rivals)
    target = max(5, rival_length + 1)
    current, paths = road_options(view)
    if own.has_longest_road:
        if rival_length < max(3, current - 2):
            return {}
        target = min(15, rival_length + 3)
    stock_ceiling = sum(r.owner == view.player_id for r in view.roads) + own.roads_left
    if target > stock_ceiling:
        return {}

    scores = {}
    for edge, (first, second) in paths.items():
        if first <= current and (second <= current or second < target):
            continue
        if own.has_longest_road and current >= target:
            continue
        scores[edge] = (
            44.0
            + 2.5 * min(first, target)
            + 1.2 * min(second, target)
            + 6 * (first >= target)
            + 2 * (second >= target)
        )
    return scores


def _army_target(rivals) -> int:
    return max(3, 1 + next((p.played_knights for p in rivals if p.has_largest_army), 2))


def _economy(view: Observation, arm: str, own, rivals, *, held_road_buffer=True) -> Action:
    pips = _vertex_pips(view, suppress_robber=True)
    production = _owned_pips(view, pips, view.player_id)
    weights = _WEIGHTS[arm]
    harvest = [sum(a * b for a, b in zip(weights, row, strict=True)) for row in pips]
    ports = _port_gains(view, production)
    quality = [value + ports.get(v, 0.0) for v, value in enumerate(harvest)]
    sites, frontier = _network(view, quality)
    city_priority, settlement_priority, development_priority = (
        (53.0, 59.0, 32.0) if arm == "road" else (65.0, 52.0, 51.0)
    )
    cities = {
        b.vertex: city_priority + 0.24 * harvest[b.vertex]
        for b in view.buildings
        if b.owner == view.player_id and b.level == 1 and own.cities_left
    }
    settlements = (
        {v: settlement_priority + 0.25 * quality[v] for v in sites} if own.settlements_left else {}
    )
    roads = {}
    if arm == "road" and own.roads_left and (held_road_buffer or not own.has_longest_road):
        roads = _award_roads(view, own, rivals)
    access_before = max((quality[v] for v in sites), default=0.0)
    if own.roads_left and own.settlements_left:
        for edge, (direct, following) in frontier.items():
            access = max(direct, 0.7 * following)
            if access >= max(5, access_before + 1):
                rank = 35 + 0.72 * access + 4 * (direct > 0)
                roads[edge] = max(rank, roads.get(edge, 0.0))

    can_draw = sum(e.kind == _DEVELOPMENT for e in view.events) < sum(view.rules.development_cards)
    can_draw |= any(a.kind == _DEVELOPMENT for a in view.legal_actions)
    if view.development_cards_remaining is not None:
        can_draw = view.development_cards_remaining > 0
    dev_preference = development_priority
    reserve_for_city = False
    if arm == "knight_city":
        army_needed = _army_target(rivals) - own.played_knights - view.development[0]
        if not own.has_largest_army and army_needed > 0:
            dev_preference += 8.0 - army_needed
        else:
            dev_preference -= 4.0
        if cities and _missing(view.hand, PUBLIC_BUILD_COSTS["BUILD_CITY"]) == 1:
            reserve_for_city = sum(view.hand) <= 7 and view.own_victory_points < 9
    by_kind = {
        "BUILD_CITY": cities,
        "BUILD_SETTLEMENT": settlements,
        "BUILD_ROAD": roads,
        _DEVELOPMENT: {None: dev_preference} if can_draw and not reserve_for_city else {},
    }
    targets = [
        (max(scores.values()), PUBLIC_BUILD_COSTS[kind])
        for kind, scores in by_kind.items()
        if scores
    ]

    def rank(action: Action) -> float:
        if action.kind != "MARITIME_TRADE":
            return by_kind.get(action.kind, {}).get(action.target, 0.0)
        after = tuple(
            h - g + r for h, g, r in zip(view.hand, action.give, action.receive, strict=True)
        )
        return max(
            (
                priority - 4 - 14 * after_gap
                for priority, cost in targets
                if (after_gap := _missing(after, cost)) < _missing(view.hand, cost)
                and after_gap <= 1
            ),
            default=0.0,
        )

    end = next(a for a in view.legal_actions if a.kind == "END_TURN")
    best = max(view.legal_actions, key=rank)
    return best if rank(best) > 0 else end


class OpeningPortfolio:
    """A fixed continuation that delegates common setup and unsupported prompts to raw."""

    def __init__(self, arm: str, *, win_guard: bool = True, held_road_buffer: bool = True):
        if arm not in ARMS:
            raise ValueError("unknown opening portfolio")
        self.arm = arm
        self.win_guard = win_guard
        self.held_road_buffer = held_road_buffer
        self.raw = PublicTurnPlannerPolicy()

    def act(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        if (
            self.arm == "raw"
            or view.rules != RulesConfig.standard()
            or view.context.kind not in ("TURN", "PLAY_TURN")
            or view.context.actor != view.context.turn_owner
        ):
            return self.raw.act(view)
        if self.win_guard and (winning := _immediate_win(view)) is not None:
            return winning
        if self.arm == "expansion":
            if (
                _context_supported(view)
                and any(a.kind == "END_TURN" for a in view.legal_actions)
                and not any(a.kind.startswith("PLAY_") for a in view.legal_actions)
            ):
                return _choose_economic(view, "expansion")
            return self.raw.act(view)

        own = next(p for p in view.players if p.player_id == view.player_id)
        rivals = tuple(p for p in view.players if p.player_id != view.player_id)
        if self.arm == "road" and view.context.free_roads:
            _, projected = road_options(view)
            return max(
                view.legal_actions,
                key=lambda a: (
                    projected.get(a.target, (0, 0))[::-1] if a.kind == "BUILD_ROAD" else (0, 0)
                ),
            )
        knight = next((a for a in view.legal_actions if a.kind == "PLAY_KNIGHT_CARD"), None)
        if knight is not None:
            robber_vertices = view.board.tile_vertices[view.robber_tile]
            robber_blocks_us = any(
                b.owner == view.player_id and b.vertex in robber_vertices for b in view.buildings
            )
            takes_army = not own.has_largest_army and own.played_knights + 1 >= _army_target(rivals)
            rivals_may_catch = any(
                p.played_knights + p.development_count >= own.played_knights for p in rivals
            )
            if (
                robber_blocks_us
                or takes_army
                or view.development[0] > 1
                or (self.arm == "knight_city" and (not own.has_largest_army or rivals_may_catch))
            ):
                return knight
        if not _context_supported(view) or not any(
            a.kind == "END_TURN" for a in view.legal_actions
        ):
            return self.raw.act(view)
        if any(
            a.kind.startswith("PLAY_") and a.kind != "PLAY_KNIGHT_CARD" for a in view.legal_actions
        ):
            action = self.raw.act(view)
            if action.kind.startswith("PLAY_"):
                return action
        return _economy(view, self.arm, own, rivals, held_road_buffer=self.held_road_buffer)
