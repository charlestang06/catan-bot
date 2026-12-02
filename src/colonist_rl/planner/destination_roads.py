"""Public settlement destinations for the bounded current-turn planner."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import floor

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Observation, ResourceVector
from ..settlement_sites import settlement_exclusion
from .immediate_turn_win import immediate_win_action
from .opening_portfolios import _owned_pips, _port_ratios, _vertex_pips
from .public_turn_planner import (
    ProjectedTurn,
    _context_supported,
    _initial_projection,
    _PublicContract,
    plan_turn,
)
from .road_continuation import _distances

_STANDARD = RulesConfig.standard()
_MAX_ROADS = 3
_TERMS = (1.0, 1.05, 0.85, 1.4, 1.25)
_FUNDING_HORIZONS = (0, 3, 6, 10, 16, 24)
_COSTS = tuple(
    tuple(
        settle + n * road
        for settle, road in zip(
            PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], PUBLIC_BUILD_COSTS["BUILD_ROAD"], strict=True
        )
    )
    for n in range(_MAX_ROADS + 1)
)


@dataclass(frozen=True)
class RoadDestination:
    vertex: int
    routes: tuple[tuple[int, ...], ...]
    pips: tuple[int, ...]
    port_gain: float
    payoff: float
    rival_roads: int | None
    contest: float


@dataclass(frozen=True)
class DestinationIntent:
    vertex: int
    route: tuple[int, ...]
    remaining_edges: tuple[int, ...]
    remaining_cost: ResourceVector
    funding_rolls: float
    value: float
    completed: bool


def _routes(view: Observation, limit: int) -> dict[int, tuple[tuple[int, ...], ...]]:
    """Enumerate bounded vacant-edge paths from the existing public road network."""
    before = _distances(view, view.roads, limit)
    sources = {v for v, distance in before.items() if distance == 0}
    blocked = settlement_exclusion(view.board, view.buildings)
    enemies = {b.vertex for b in view.buildings if b.owner != view.player_id}
    occupied = {road.edge for road in view.roads}
    adjacent = [[] for _ in view.board.vertices]
    for i, (a, b) in enumerate(view.board.edges):
        if i not in occupied and a not in enemies and b not in enemies:
            adjacent[a].append((b, i))
            adjacent[b].append((a, i))
    routes: dict[int, list[tuple[int, ...]]] = {}

    def walk(vertex: int, route: tuple[int, ...], visited: frozenset[int]):
        if vertex not in blocked:
            routes.setdefault(vertex, []).append(route)
        if len(route) < limit:
            for other, edge in adjacent[vertex]:
                if other not in visited and other not in sources:
                    walk(other, (*route, edge), visited | {other})

    for start in sorted(sources - enemies):
        walk(start, (), frozenset((start,)))
    return {
        vertex: tuple(sorted(paths, key=lambda p: (len(p), p))) for vertex, paths in routes.items()
    }


def _contest(view: Observation, sites) -> dict[int, tuple[int | None, float]]:
    """Find public rival routes to a site or to a legal adjacent denial site."""
    spacing = settlement_exclusion(view.board, view.buildings)
    neighbors = [{i} for i in range(len(view.board.vertices))]
    for a, b in view.board.edges:
        neighbors[a].add(b)
        neighbors[b].add(a)
    estimates = {}
    for rival in view.players:
        if rival.player_id == view.player_id or not rival.settlements_left:
            continue
        reach = _distances(
            replace(view, player_id=rival.player_id), view.roads, min(_MAX_ROADS, rival.roads_left)
        )
        for v in sites:
            steps = min((reach.get(w, 4) for w in neighbors[v] - spacing), default=4)
            if steps == 4:
                continue
            readiness = min(1.0, 0.42 + rival.resource_count / 10)
            risk = (0.72, 0.49, 0.30, 0.16)[steps] * readiness
            old_distance, old_risk = estimates.get(v, (steps, 0.0))
            estimates[v] = min(old_distance, steps), max(old_risk, risk)
    return estimates


def _ports(view, vertex, own_pips, site_pips, ratios):
    after = list(ratios)
    for port in view.board.ports:
        if vertex in port.vertices:
            for i, resource in enumerate(RESOURCES):
                if port.resource in (None, resource):
                    after[i] = min(after[i], port.ratio)
    return sum(
        (held + addition) * (1 / new - 1 / original)
        for held, addition, new, original in zip(own_pips, site_pips, after, ratios, strict=True)
    )


def _remaining(route, built):
    # The far endpoint of any projected own road is already connected.
    for i in range(len(route) - 1, -1, -1):
        if route[i] in built:
            return route[i + 1 :]
    return route


class DestinationEvaluator:
    """Decision-local additive score with a named candidate and a full build price."""

    def __init__(self, view, initial, destinations, production, ratios):
        self.view = view
        self.destinations = destinations
        self.production = production
        self.ratios = ratios
        self._funding_cache = {}
        self._geometry_cache = {}
        self._initial = self.best_intent(initial)

    def _funding_rolls(self, hand, roads):
        key = (hand, roads)
        if key not in self._funding_cache:
            cost = _COSTS[roads]
            previous, previous_time = 0.0, 0
            for rolls in _FUNDING_HORIZONS:
                reserves = [
                    held + pips * rolls / 36 - need
                    for held, pips, need in zip(hand, self.production, cost, strict=True)
                ]
                shortfall = sum(max(0.0, -count) for count in reserves) - sum(
                    floor(max(0.0, count) / ratio)
                    for count, ratio in zip(reserves, self.ratios, strict=True)
                )
                if shortfall <= 0.00001:
                    self._funding_cache[key] = (
                        previous_time + (rolls - previous_time) * previous / (previous - shortfall)
                        if rolls and shortfall < previous
                        else float(rolls)
                    )
                    break
                previous, previous_time = shortfall, rolls
            else:
                self._funding_cache[key] = min(42, previous_time + 4 * previous)
        return self._funding_cache[key]

    def _geometry(self, state):
        key = (state.buildings, state.roads, state.roads_left, state.settlements_left)
        if key in self._geometry_cache:
            return self._geometry_cache[key]
        view = self.view
        blocked = settlement_exclusion(view.board, state.buildings)
        own_sites = {b.vertex for b in state.buildings if b.owner == view.player_id}
        built = {r.edge for r in state.roads if r.owner == view.player_id}
        options = []
        for destination in self.destinations:
            if destination.vertex in own_sites:
                options.append((destination, destination.routes[0], (), True))
            elif state.settlements_left and destination.vertex not in blocked:
                ranked = [
                    (remaining, route)
                    for route in destination.routes
                    if len(remaining := _remaining(route, built)) <= state.roads_left
                ]
                if ranked:
                    remaining, route = min(
                        ranked, key=lambda pair: (len(pair[0]), len(pair[1]), pair)
                    )
                    options.append((destination, route, remaining, False))
        self._geometry_cache[key] = tuple(options)
        return self._geometry_cache[key]

    def best_intent(
        self, state: ProjectedTurn, *, vertex: int | None = None
    ) -> DestinationIntent | None:
        best = None
        for destination, route, remaining, completed in self._geometry(state):
            if vertex is not None and destination.vertex != vertex:
                continue
            if completed:
                # Base score already counts the actual point and nominal production.
                cost, waits = (0, 0, 0, 0, 0), 0.0
                value = 0.64 * destination.payoff
            else:
                roads = len(remaining)
                cost, waits = _COSTS[roads], self._funding_rolls(state.hand, roads)
                danger = destination.contest * (0.45 + 0.13 * roads + min(0.14, waits / 90))
                value = destination.payoff * (1 - danger) / (1 + 0.82 * roads + 0.12 * waits)
            if best is None or value > best.value:
                best = DestinationIntent(
                    destination.vertex, route, remaining, cost, waits, value, completed
                )
        return best

    def __call__(self, view: Observation, projected: ProjectedTurn, handcraft_micro: int) -> int:
        if view is not self.view:
            return handcraft_micro
        intent = self.best_intent(projected)
        start = self._initial.value if self._initial else 0.0
        after = intent.value if intent else 0.0
        return handcraft_micro + round((after - start) * 1_000_000)


def destination_evaluator(view: Observation) -> DestinationEvaluator | None:
    """Make an additive planner scorer for this actual root and its projections."""
    if (
        not _context_supported(view)
        or view.rules != _STANDARD
        or not any(a.kind in ("BUILD_ROAD", "MARITIME_TRADE") for a in view.legal_actions)
    ):
        return None
    try:
        initial = _initial_projection(view)
    except (_PublicContract, StopIteration):
        return None
    if not initial.settlements_left or not initial.roads_left:
        return None
    routes = _routes(view, min(_MAX_ROADS, initial.roads_left))
    pips = _vertex_pips(view, suppress_robber=False)
    own = _owned_pips(view, pips, view.player_id)
    unblocked = _owned_pips(view, _vertex_pips(view, suppress_robber=True), view.player_id)
    production = tuple((a + b) / 2 for a, b in zip(own, unblocked, strict=True))
    ratios = _port_ratios(view, view.player_id)
    contest = _contest(view, routes)
    destinations = []
    for v, paths in sorted(routes.items()):
        local = pips[v]
        port = _ports(view, v, own, local, ratios)
        if sum(local) < 3 and port < 0.6:
            continue
        weighted = sum(a * b for a, b in zip(local, _TERMS, strict=True))
        complement = sum(
            p * max(0.0, 1 - existing / 8) for p, existing in zip(local, own, strict=True)
        )
        value = 4 + 0.70 * weighted + 0.52 * complement + 3.5 * port
        rival_roads, risk = contest.get(v, (None, 0.0))
        destinations.append(RoadDestination(v, paths, tuple(local), port, value, rival_roads, risk))
    if not any(site.routes[0] for site in destinations):
        return None
    return DestinationEvaluator(view, initial, tuple(destinations), production, ratios)


class DestinationRoadPolicy:
    """Experimental nonpersistent continuation with the shared immediate-win guard."""

    def act(self, view: Observation) -> Action:
        if len(view.legal_actions) == 1:
            return view.legal_actions[0]
        return (
            immediate_win_action(view)
            or plan_turn(view, evaluator=destination_evaluator(view)).first_action
        )
