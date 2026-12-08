"""A bounded race-to-ten teacher using the same player view as its student.

Only the current root is executable. Current-turn continuations use conservative
public stock bounds. Forecast turns use a feasible public bank estimate, keep the
robber fixed, and charge each projected trade and build. Rival point deadlines
and closing sites are stress scenarios, so the scores are not win probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cache
from random import Random

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Building, Observation, ResourceVector, Road
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from .public_turn_planner import (
    _SUPPORTED,
    PlannedStep,
    ProjectedTurn,
    PublicTurnPlannerPolicy,
    _context_supported,
    _initial_projection,
    _PublicContract,
    _root_transition,
    _Shape,
    _transition,
)

_HORIZON = 6
_PATH_COUNT = 24
_RIVAL_PACES = (1, 2)
_MAX_ROOTS = 6
_WEIGHTS = (20, 21, 17, 28, 25)
_ROAD_COST = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_SETTLEMENT_COST = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_CITY_COST = PUBLIC_BUILD_COSTS["BUILD_CITY"]
_EXPANSION_COST = tuple(a + b for a, b in zip(_ROAD_COST, _SETTLEMENT_COST, strict=True))


def _dice_paths() -> tuple[tuple[tuple[int, ...], ...], ...]:
    rng = Random(20261202)
    return tuple(
        tuple(
            tuple(rng.randint(1, 6) + rng.randint(1, 6) for _ in range(4)) for _ in range(_HORIZON)
        )
        for _ in range(_PATH_COUNT)
    )


_DICE_PATHS = _dice_paths()


@dataclass(frozen=True)
class RaceRoot:
    action: Action
    wins: int
    points: int
    route: tuple[Action, ...]


@dataclass(frozen=True)
class RaceDecision:
    action: Action
    raw_action: Action
    roots: tuple[RaceRoot, ...]
    reason: str


@dataclass(frozen=True)
class _Root:
    action: Action
    state: ProjectedTurn
    holder: int | None


@dataclass(frozen=True)
class _Route:
    steps: tuple[PlannedStep, ...]
    cost: ResourceVector
    quality: int


def _vector(index: int, count: int) -> ResourceVector:
    return tuple(count if i == index else 0 for i in range(5))


def _as_step(action: Action) -> PlannedStep:
    return PlannedStep(action.kind, action.target, action.give, action.receive)


def _as_intention(step: PlannedStep) -> Action:
    return Action(step.kind, target=step.target, give=step.give, receive=step.receive)


def _deficit(hand: ResourceVector, cost: ResourceVector) -> int:
    return sum(max(0, needed - held) for held, needed in zip(hand, cost, strict=True))


def _trail_length(edges: tuple[tuple[int, int], ...], blockers: frozenset[int]) -> int:
    """Longest edge-simple trail under the corrected engine's terminal vertex rule."""
    if len(edges) < 5:
        # Only lengths of five or more can change ownership.
        return len(edges)
    incident: dict[int, list[tuple[int, int]]] = {}
    for index, (a, b) in enumerate(edges):
        bit = 1 << index
        incident.setdefault(a, []).append((b, bit))
        incident.setdefault(b, []).append((a, bit))

    @cache
    def walk(vertex: int, used: int) -> int:
        if used and vertex in blockers:
            return 0
        return max(
            (1 + walk(other, used | bit) for other, bit in incident[vertex] if not used & bit),
            default=0,
        )

    return max(walk(vertex, 0) for vertex in incident)


class _PublicRace:
    """Decision-local geometry and cached projections shared across candidate roots."""

    def __init__(self, view: Observation):
        self.view = view
        self.actor = view.player_id
        self.initial = _initial_projection(view)
        self.own = next(p for p in view.players if p.player_id == self.actor)
        self.holder = next((p.player_id for p in view.players if p.has_longest_road), None)
        self.rivals = tuple(p for p in view.players if p.player_id != self.actor)
        self.opponent_cards = sum(p.resource_count for p in self.rivals)
        self.target = view.rules.victory_points
        self.blockers = frozenset(b.vertex for b in view.buildings if b.owner != self.actor)
        self.initial_owned = frozenset(b.vertex for b in view.buildings if b.owner == self.actor)
        board = view.board
        self.rival_edges = {
            p.player_id: tuple(board.edges[r.edge] for r in view.roads if r.owner == p.player_id)
            for p in self.rivals
        }
        self.vertex_pips = [0 for _ in board.vertices]
        self.yields = [[] for _ in board.vertices]
        self.port_terms = [[] for _ in board.vertices]
        for tile, vertices in zip(board.tiles, board.tile_vertices, strict=True):
            if tile.id == view.robber_tile or tile.resource not in RESOURCES or tile.number == 0:
                continue
            resource = RESOURCES.index(tile.resource)
            for vertex in vertices:
                self.yields[vertex].append((tile.number, resource))
                self.vertex_pips[vertex] += (6 - abs(7 - tile.number)) * _WEIGHTS[resource]
        for port in board.ports:
            for vertex in port.vertices:
                self.port_terms[vertex].append((port.resource, port.ratio))

        # Keep caches attached to this decision so no histories or state accumulate.
        self._geometry = cache(self._geometry)
        self._ratios = cache(self._ratios)
        self._production = cache(self._production)
        self._road_holder = cache(self._road_holder)
        self._routes = cache(self._routes)
        self._turn = cache(self._turn)
        self._roll = cache(self._roll)

        blocked = settlement_exclusion(board, view.buildings)
        contested = set()
        for rival in self.rivals:
            if not rival.settlements_left:
                continue
            contested.update(
                connected_settlement_sites(
                    board,
                    view.buildings,
                    view.roads,
                    rival.player_id,
                )
            )
            if rival.roads_left:
                for edge in connectable_road_edges(
                    board, view.buildings, view.roads, rival.player_id
                ):
                    contested.update(v for v in board.edges[edge] if v not in blocked)
        self.contested = frozenset(contested)

    def _geometry(self, buildings: tuple[Building, ...], roads: tuple[Road, ...]) -> _Shape:
        board = self.view.board
        sites = connected_settlement_sites(board, buildings, roads, self.actor)
        edges = connectable_road_edges(board, buildings, roads, self.actor)
        cities = tuple(b.vertex for b in buildings if b.owner == self.actor and b.level == 1)
        return _Shape(sites, edges, cities, 0.0, 0.0, self._ratios(buildings))

    def _ratios(self, buildings: tuple[Building, ...]) -> ResourceVector:
        result = [4] * 5
        for building in buildings:
            if building.owner != self.actor:
                continue
            for resource, ratio in self.port_terms[building.vertex]:
                for i, item in enumerate(RESOURCES):
                    if resource is None or resource == item:
                        result[i] = min(result[i], ratio)
        return tuple(result)

    def _production(self, buildings: tuple[Building, ...]):
        mine = [[0] * 5 for _ in range(13)]
        all_players = [[0] * 5 for _ in range(13)]
        for building in buildings:
            for number, resource in self.yields[building.vertex]:
                all_players[number][resource] += building.level
                if building.owner == self.actor:
                    mine[number][resource] += building.level
        return mine, all_players

    def _road_holder(self, buildings, roads, incumbent):
        board = self.view.board
        own_edges = tuple(board.edges[r.edge] for r in roads if r.owner == self.actor)
        lengths = {self.actor: _trail_length(own_edges, self.blockers)}
        owned = {b.vertex for b in buildings if b.owner == self.actor}
        added = owned - self.initial_owned
        for rival in self.rivals:
            edges = self.rival_edges[rival.player_id]
            if any(sum(vertex in edge for edge in edges) > 1 for vertex in added):
                blockers = frozenset(b.vertex for b in buildings if b.owner != rival.player_id)
                lengths[rival.player_id] = _trail_length(edges, blockers)
            else:
                lengths[rival.player_id] = rival.longest_road
        longest = max(lengths.values())
        if longest < 5:
            return None
        leaders = [player for player, length in lengths.items() if length == longest]
        if incumbent in leaders:
            return incumbent
        return leaders[0] if len(leaders) == 1 else None

    def _award_after(self, state: ProjectedTurn, prior: int | None, kind: str) -> int | None:
        if kind in ("BUILD_SETTLEMENT", "BUILD_ROAD"):
            return self._road_holder(state.buildings, state.roads, prior)
        return prior

    def points(self, state: ProjectedTurn, holder: int | None) -> int:
        return (
            self.view.own_victory_points
            + state.building_point_gain
            + 2 * (int(holder == self.actor) - int(self.holder == self.actor))
        )

    def _rival_points(self, holder: int | None) -> int:
        return max(
            p.victory_points + 2 * (int(holder == p.player_id) - int(self.holder == p.player_id))
            for p in self.rivals
        )

    def _port_gain(self, vertex: int, ratios: ResourceVector) -> int:
        return sum(
            max(
                (
                    max(0, ratios[i] - ratio)
                    for key, ratio in self.port_terms[vertex]
                    if key is None or key == resource
                ),
                default=0,
            )
            for i, resource in enumerate(RESOURCES)
        )

    def guaranteed_root(self) -> tuple[Action, int] | None:
        view = self.view
        if view.own_victory_points < self.target - 3:
            return None
        context = view.context
        if context.kind not in ("TURN", "PLAY_TURN") or context.turn_owner != self.actor:
            return None
        shape = self._geometry(self.initial.buildings, self.initial.roads)
        for action in view.legal_actions:
            kind = action.kind
            if kind == "PLAY_KNIGHT_CARD" and not self.own.has_largest_army:
                army = next((p.played_knights for p in self.rivals if p.has_largest_army), 2)
                gain = 2 if self.own.played_knights + 1 >= max(3, army + 1) else 0
            elif kind == "BUILD_ROAD" and context.free_roads and action.target in shape.edges:
                roads = tuple(
                    sorted(
                        (*self.initial.roads, Road(action.target, self.actor)),
                        key=lambda road: road.edge,
                    )
                )
                holder = self._road_holder(self.initial.buildings, roads, self.holder)
                gain = 2 * (int(holder == self.actor) - int(self.holder == self.actor))
            elif kind in ("BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD"):
                root = self._project_root(action)
                gain = (
                    self.points(root.state, root.holder) - view.own_victory_points
                    if root is not None
                    else 0
                )
            else:
                continue
            if view.own_victory_points + gain >= self.target:
                return action, gain
        return None

    def _project_root(self, action: Action) -> _Root | None:
        shape = self._geometry(self.initial.buildings, self.initial.roads)
        if action.kind == "BUILD_ROAD" and action.target not in shape.edges:
            return None  # The corrected engine and the public graph must agree.
        state = _root_transition(self.view, self.initial, action, shape)
        if state is None:
            return None
        return _Root(action, state, self._award_after(state, self.holder, action.kind))

    def propose(self, raw: Action) -> tuple[_Root, ...]:
        if raw.kind not in _SUPPORTED or not _context_supported(self.view):
            return ()
        roots = [
            root
            for action in self.view.legal_actions
            if action.kind in _SUPPORTED and (root := self._project_root(action)) is not None
        ]
        raw_root = next((root for root in roots if root.action is raw), None)
        if raw_root is None:
            return ()
        proposed = [raw_root]
        ratios = self._ratios(self.initial.buildings)

        def add(kind, key, predicate=lambda _root: True):
            available = [r for r in roots if r.action.kind == kind and predicate(r)]
            if available:
                root = max(available, key=key)
                if not any(item.action is root.action for item in proposed):
                    proposed.append(root)

        def build_quality(root):
            return self.points(root.state, root.holder), self.vertex_pips[root.action.target]

        def trade_quality(root):
            shape = self._geometry(root.state.buildings, root.state.roads)
            costs = []
            if shape.cities and root.state.cities_left:
                costs.append(_CITY_COST)
            if shape.sites and root.state.settlements_left:
                costs.append(_SETTLEMENT_COST)
            if shape.edges and root.state.roads_left and root.state.settlements_left:
                costs.append(_EXPANSION_COST)
            return max(
                (
                    _deficit(self.initial.hand, cost) - _deficit(root.state.hand, cost)
                    for cost in costs
                ),
                default=-1,
            )

        def road_quality(root):
            shape = self._geometry(root.state.buildings, root.state.roads)
            return (
                self.points(root.state, root.holder),
                max((self.vertex_pips[v] for v in shape.sites), default=0),
            )

        add("END_TURN", lambda _: 0)
        add(
            "BUILD_ROAD",
            road_quality,
            lambda r: self.points(r.state, r.holder) > self.view.own_victory_points,
        )
        add(
            "BUILD_SETTLEMENT",
            lambda r: (self._port_gain(r.action.target, ratios), build_quality(r)),
            lambda r: self._port_gain(r.action.target, ratios) > 0,
        )
        add("MARITIME_TRADE", trade_quality, lambda r: trade_quality(r) > 0)
        add("BUILD_CITY", build_quality)
        add("BUILD_SETTLEMENT", build_quality)
        add("BUILD_ROAD", road_quality)
        return tuple(proposed[:_MAX_ROOTS])

    def _routes(self, buildings, roads, settlements_left, cities_left, roads_left, closed, holder):
        shape = self._geometry(buildings, roads)
        routes = []
        if cities_left and shape.cities:
            city = max(shape.cities, key=self.vertex_pips.__getitem__)
            routes.append(
                _Route((PlannedStep("BUILD_CITY", city),), _CITY_COST, self.vertex_pips[city])
            )
        ratios = self._ratios(buildings)

        def site_quality(vertex):
            return self.vertex_pips[vertex] + 32 * self._port_gain(vertex, ratios)

        if settlements_left:
            open_sites = [vertex for vertex in shape.sites if vertex not in closed]
            if open_sites:
                site = max(open_sites, key=site_quality)
                routes.append(
                    _Route(
                        (PlannedStep("BUILD_SETTLEMENT", site),),
                        _SETTLEMENT_COST,
                        site_quality(site),
                    )
                )
            if roads_left:
                unavailable = settlement_exclusion(self.view.board, buildings) | closed
                expansions = [
                    (edge, v)
                    for edge in shape.edges
                    for v in self.view.board.edges[edge]
                    if v not in unavailable and v not in shape.sites
                ]
                if expansions:
                    edge, site = max(expansions, key=lambda pair: site_quality(pair[1]))
                    routes.append(
                        _Route(
                            (
                                PlannedStep("BUILD_ROAD", edge),
                                PlannedStep("BUILD_SETTLEMENT", site),
                            ),
                            _EXPANSION_COST,
                            site_quality(site),
                        )
                    )
        if roads_left and holder != self.actor and sum(r.owner == self.actor for r in roads) >= 4:
            for edge in shape.edges:
                projected = tuple(sorted((*roads, Road(edge, self.actor)), key=lambda r: r.edge))
                if self._road_holder(buildings, projected, holder) == self.actor:
                    routes.append(_Route((PlannedStep("BUILD_ROAD", edge),), _ROAD_COST, 0))
                    break
        return tuple(routes)

    def _fund(self, state: ProjectedTurn, cost: ResourceVector) -> tuple[PlannedStep, ...] | None:
        needs = [max(0, c - h) for c, h in zip(cost, state.hand, strict=True)]
        if not any(needs):
            return ()
        if any(need > available for need, available in zip(needs, state.bank_lower, strict=True)):
            return None
        ratios = self._ratios(state.buildings)
        surplus = [h - c for c, h in zip(cost, state.hand, strict=True)]
        donors = [i for i, count in enumerate(surplus) if count >= ratios[i]]
        if sum(surplus[i] // ratios[i] for i in donors) < sum(needs):
            return None
        steps = []
        for resource, need in enumerate(needs):
            for _ in range(need):
                donor = min(donors, key=lambda i: (ratios[i], -surplus[i], i))
                steps.append(
                    PlannedStep(
                        "MARITIME_TRADE",
                        give=_vector(donor, ratios[donor]),
                        receive=_vector(resource, 1),
                    )
                )
                surplus[donor] -= ratios[donor]
                if surplus[donor] < ratios[donor]:
                    donors.remove(donor)
        return tuple(steps)

    def _play(self, state, holder, steps):
        for step in steps:
            new = _transition(self.view, state, step, self._geometry(state.buildings, state.roads))
            if new is None:
                return None
            holder = self._award_after(new, holder, step.kind)
            state = new
            if self.points(state, holder) >= self.target:
                break
        return state, holder

    def _turn(self, state: ProjectedTurn, holder: int | None, closed: frozenset[int]):
        played = []
        while self.points(state, holder) < self.target:
            routes = self._routes(
                state.buildings,
                state.roads,
                state.settlements_left,
                state.cities_left,
                state.roads_left,
                closed,
                holder,
            )
            best = None
            for route in routes:
                funding = self._fund(state, route.cost)
                if funding is None:
                    continue
                steps = (*funding, *route.steps)
                result = self._play(state, holder, steps)
                if result is None:
                    continue
                after, new_holder = result
                gain = self.points(after, new_holder) - self.points(state, holder)
                if gain <= 0:
                    continue
                score = (gain, route.quality, sum(after.hand), -len(steps))
                if best is None or score > best[0]:
                    best = score, after, new_holder, steps
            if best is None:
                break
            _, state, holder, steps = best
            played.extend(steps)
        return state, holder, tuple(played)

    def _forecast_bank(self, state: ProjectedTurn) -> ProjectedTurn:
        # Spread the observed total bank count over the feasible per-resource ranges.
        bank = list(state.bank_lower)
        remainder = sum(self.view.rules.bank_resources) - self.opponent_cards - sum(state.hand)
        for _ in range(remainder - sum(bank)):
            eligible = [i for i in range(5) if bank[i] < state.bank_upper[i]]
            bank[min(eligible, key=lambda i: (bank[i], i))] += 1
        result = tuple(bank)
        return replace(state, bank_lower=result, bank_upper=result)

    def _roll(self, state: ProjectedTurn, rolls: tuple[int, ...]) -> ProjectedTurn:
        hand = list(state.hand)
        bank = list(state.bank_lower)
        mine, total = self._production(state.buildings)
        for roll in rolls:
            if roll == 7:
                if sum(hand) > self.view.rules.robber_discard_threshold:
                    for _ in range(sum(hand) // 2):
                        discard = max(range(5), key=lambda i: (hand[i], -_WEIGHTS[i]))
                        hand[discard] -= 1
                        bank[discard] += 1
                continue
            for i, gain in enumerate(mine[roll]):
                if gain and total[roll][i] <= bank[i]:
                    hand[i] += gain
                    bank[i] -= gain
        # Rival production can block a payout on a scarce roll. Their later
        # spending is approximated by recycling their production before the next roll.
        stock = tuple(bank)
        return replace(state, hand=tuple(hand), bank_lower=stock, bank_upper=stock)

    def evaluate(self, root: _Root) -> RaceRoot:
        state, holder = root.state, root.holder
        suffix = ()
        if root.action.kind != "END_TURN":
            state, holder, suffix = self._turn(state, holder, frozenset())
        route = (root.action, *map(_as_intention, suffix))
        base = self.view.own_victory_points
        starting = self.points(state, holder)
        if starting >= self.target:
            scenarios = _PATH_COUNT * len(_RIVAL_PACES)
            return RaceRoot(root.action, scenarios, scenarios * (starting - base), route)
        initial = self._forecast_bank(state)
        wins = points = 0
        for pace in _RIVAL_PACES:
            for trajectory in _DICE_PATHS:
                future, leader, score = initial, holder, starting
                for round_number, rolls in enumerate(trajectory, start=1):
                    if self._rival_points(leader) + round_number // pace >= self.target:
                        break  # Opponent turns precede the next focal turn.
                    future = self._roll(future, rolls)
                    closed = self.contested if round_number >= pace else frozenset()
                    future, leader, _ = self._turn(future, leader, closed)
                    score = self.points(future, leader)
                    if score >= self.target:
                        wins += 1
                        break
                points += score - base
        return RaceRoot(root.action, wins, points, route)


class RaceToTenPolicy:
    """Rank a bounded slate of exact legal roots. Tied scores retain the parent."""

    def __init__(self, parent=None):
        self.parent = PublicTurnPlannerPolicy() if parent is None else parent

    def _prepare(self, view: Observation, raw: Action):
        if not any(raw is action for action in view.legal_actions):
            raise ValueError("parent must return an original legal action")
        if view.own_victory_points < 6 or view.rules != RulesConfig.standard():
            return None, None, ()
        if any(port.ratio not in (2, 3, 4) for port in view.board.ports):
            return None, None, ()
        if not _context_supported(view) and not any(
            a.kind in ("PLAY_KNIGHT_CARD", "BUILD_ROAD") for a in view.legal_actions
        ):
            return None, None, ()
        try:
            race = _PublicRace(view)
        except _PublicContract:
            return None, None, ()
        guaranteed = race.guaranteed_root()
        if guaranteed is not None:
            return race, guaranteed, ()
        return race, None, race.propose(raw)

    def candidates(self, view: Observation, raw_action: Action | None = None) -> tuple[Action, ...]:
        raw = self.parent.act(view) if raw_action is None else raw_action
        _, guaranteed, proposed = self._prepare(view, raw)
        if guaranteed is not None:
            return (guaranteed[0],)
        return tuple(root.action for root in proposed) or (raw,)

    def rank(self, view: Observation) -> RaceDecision:
        raw = self.parent.act(view)
        race, guaranteed, proposed = self._prepare(view, raw)
        if guaranteed is not None:
            action, gain = guaranteed
            scenarios = _PATH_COUNT * len(_RIVAL_PACES)
            return RaceDecision(
                action,
                raw,
                (RaceRoot(action, scenarios, scenarios * gain, (action,)),),
                "guaranteed_win",
            )
        if len(proposed) < 2:
            return RaceDecision(raw, raw, (), "parent_fallback")
        results = tuple(race.evaluate(root) for root in proposed)
        ordered = tuple(sorted(results, key=lambda r: (-r.wins, -r.points, r.action is not raw)))
        winner = ordered[0].action
        return RaceDecision(winner, raw, ordered, "race" if winner is not raw else "parent")

    def act(self, view: Observation) -> Action:
        return self.rank(view).action
