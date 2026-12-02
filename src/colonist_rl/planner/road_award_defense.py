"""Public Longest Road defense with incumbent ties and minimum current spend."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from heapq import heappop, heappush
from itertools import count

from ..board import BoardSpec, RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import ZERO, Action, Building, Observation, PublicPlayer, Road
from ..race_ssl import _dice_distribution, _per_roll
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from .immediate_turn_win import immediate_win_action
from .opening_portfolios import OpeningPortfolio, _longest_trail, _port_ratios
from .public_turn_planner import (
    PlannedStep,
    PositionEvaluator,
    ProjectedTurn,
    TurnPlannerConfig,
    _context_supported,
    _Geometry,
    _GeometryCap,
    _initial_projection,
    _PublicContract,
    _root_transition,
    _transition,
    _Work,
)

DEFENSE_MODES = ("ordinary", "fixed", "minimum")
THREAT_MINIMUM = 0.35
MAX_RIVAL_ROADS = 2
MAX_DEFENSE_STEPS = 3
_MAX_DEFENSE_NODES = 192
_STANDARD = RulesConfig.standard()
_ROAD = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_SETTLEMENT = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_BUILD_KINDS = frozenset(("BUILD_ROAD", "BUILD_SETTLEMENT"))
_ALLOWED = _BUILD_KINDS | {"MARITIME_TRADE"}
_LOSS_WEIGHT = 240_000_000
_WIN_WEIGHT = 600_000_000
_CONFIG = TurnPlannerConfig(max_geometry_visits=200_000)


@dataclass(frozen=True)
class RoadThreat:
    rival: int
    roads: tuple[int, ...]
    cut: int | None
    confidence: float
    holder_after: int | None
    length: int
    game_winning: bool


@dataclass(frozen=True)
class DefensePlan:
    action: Action
    steps: tuple[PlannedStep, ...]
    net_cards: int
    neutralizes: str


def _hand_bounds(view: Observation, rival: PublicPlayer):
    belief = next((b for b in view.beliefs if b.player_id == rival.player_id), None)
    if belief is None or not sum(belief.lower) <= rival.resource_count <= sum(belief.upper):
        return ZERO, ZERO
    central = [
        min(hi, max(lo, int(value)))
        for lo, value, hi in zip(belief.lower, belief.expected, belief.upper, strict=True)
    ]
    # Round the representative without exceeding the public total or per-type bounds.
    while sum(central) < rival.resource_count:
        index = max(
            (i for i, n in enumerate(central) if n < belief.upper[i]),
            key=lambda i: belief.expected[i] - central[i],
        )
        central[index] += 1
    while sum(central) > rival.resource_count:
        index = min(
            (i for i, n in enumerate(central) if n > belief.lower[i]),
            key=lambda i: belief.expected[i] - central[i],
        )
        central[index] -= 1
    return belief.lower, tuple(central)


def _affords(hand, cost, ratios, trade_supply) -> bool:
    short = None
    for i, (held, need) in enumerate(zip(hand, cost, strict=True)):
        if held >= need:
            continue
        if need - held != 1 or short is not None:
            return False
        short = i
    return short is None or (
        trade_supply[short]
        and any(held >= need + ratio for held, need, ratio in zip(hand, cost, ratios, strict=True))
    )


@lru_cache(maxsize=4096)
def _credibility(outcomes, rolls, lower, center, ratios, supplied, recipe):
    floor = typical = 0
    for gain, frequency in outcomes:
        floor_hand = tuple(a + b for a, b in zip(lower, gain, strict=True))
        if _affords(floor_hand, recipe, ratios, supplied):
            floor += frequency
            typical += frequency
        elif lower != center:
            center_hand = tuple(a + b for a, b in zip(center, gain, strict=True))
            if _affords(center_hand, recipe, ratios, supplied):
                typical += frequency
    return (0.4 * floor + 0.6 * typical) / 36**rolls


def _funding(view, rival, production, bank_floor, min_road_only, can_cut):
    actor = rival.player_id
    rolls = (actor - view.player_id) % len(view.players)
    outcomes = _dice_distribution(production[actor], rolls)
    lower, center = _hand_bounds(view, rival)
    ratios = _port_ratios(view, actor)
    # Reserve each resource's largest single-roll demand on each intervening roll.
    supplied = tuple(
        bank_floor[i] > rolls * max(sum(by_roll[r][i] for by_roll in production) for r in range(11))
        for i in range(5)
    )
    result = {}
    for roads in range(1 + min(MAX_RIVAL_ROADS, rival.roads_left)):
        for settlement in range(1 + int(can_cut)):
            if not settlement and roads < min_road_only:
                continue
            recipe = tuple(
                roads * r + settlement * s for r, s in zip(_ROAD, _SETTLEMENT, strict=True)
            )
            credibility = _credibility(outcomes, rolls, lower, center, ratios, supplied, recipe)
            if credibility >= THREAT_MINIMUM:
                result[roads, bool(settlement)] = credibility
    return result


@lru_cache(maxsize=8192)
def _trail(board: BoardSpec, edges: tuple[int, ...], blockers: tuple[int, ...]) -> int:
    return _longest_trail(tuple(board.edges[e] for e in edges), frozenset(blockers))


def _lengths(board, buildings, roads, players):
    return {
        p.player_id: _trail(
            board,
            tuple(sorted(r.edge for r in roads if r.owner == p.player_id)),
            tuple(sorted(b.vertex for b in buildings if b.owner != p.player_id)),
        )
        for p in players
    }


def _holder(lengths, incumbent):
    longest = max(lengths.values())
    if longest < 5:
        return None
    leaders = [seat for seat, length in lengths.items() if length == longest]
    return incumbent if incumbent in leaders else (leaders[0] if len(leaders) == 1 else None)


def _route_geometry(board, buildings, roads, rival, additions, cut):
    for edge in additions:
        if edge not in connectable_road_edges(board, buildings, roads, rival):
            return None
        roads = (*roads, Road(edge, rival))
    if cut is not None:
        if cut not in connected_settlement_sites(board, buildings, roads, rival):
            return None
        buildings = (*buildings, Building(cut, rival))
    return buildings, roads


def _outcome(view, buildings, roads, rival, path, cut, credibility):
    lengths = _lengths(view.board, buildings, roads, view.players)
    holder = _holder(lengths, view.player_id)
    if holder == view.player_id:
        return None
    seats = len(view.players)
    attack_order = (rival - view.player_id) % seats
    winning = any(
        p.player_id == holder
        and (p.player_id - view.player_id) % seats >= attack_order
        and p.victory_points + 2 + int(cut is not None and holder == rival)
        >= view.rules.victory_points
        for p in view.players
    )
    return RoadThreat(rival, path, cut, credibility, holder, lengths[rival], winning)


def _reachable_cuts(view, rival, cut_targets):
    if not cut_targets or not rival.settlements_left:
        return set()
    owner = rival.player_id
    blocked = {b.vertex for b in view.buildings if b.owner != owner}
    network = {b.vertex for b in view.buildings if b.owner == owner}
    network.update(v for r in view.roads if r.owner == owner for v in view.board.edges[r.edge])
    occupied = {r.edge for r in view.roads}
    for _ in range(min(MAX_RIVAL_ROADS, rival.roads_left)):
        open_vertices = network - blocked
        network.update(
            v
            for edge, (a, b) in enumerate(view.board.edges)
            if edge not in occupied and (a in open_vertices or b in open_vertices)
            for v in (a, b)
        )
    return cut_targets.intersection(network)


def _rival_routes(view, rival, funded, cut_targets):
    if not funded:
        return
    board, seat = view.board, rival.player_id
    max_roads = max(n for n, _ in funded)
    frontier = [((), view.roads)]
    for depth in range(max_roads + 1):
        following = []
        for path, pieces in frontier:
            if confidence := funded.get((depth, False)):
                result = _outcome(view, view.buildings, pieces, seat, path, None, confidence)
                if result is not None:
                    yield result
            if cut_targets and (confidence := funded.get((depth, True))):
                sites = connected_settlement_sites(board, view.buildings, pieces, seat)
                for vertex in cut_targets.intersection(sites):
                    buildings = (*view.buildings, Building(vertex, seat))
                    result = _outcome(view, buildings, pieces, seat, path, vertex, confidence)
                    if result is not None:
                        yield result
            if depth < max_roads:
                following.extend(
                    ((*path, edge), (*pieces, Road(edge, seat)))
                    for edge in connectable_road_edges(board, view.buildings, pieces, seat)
                )
        frontier = following


def _loss(threats) -> tuple[bool, int]:
    winning = any(t.game_winning for t in threats)
    penalty = max(
        (round(t.confidence * (_WIN_WEIGHT if t.game_winning else _LOSS_WEIGHT)) for t in threats),
        default=0,
    )
    return winning, penalty


@dataclass
class RoadDefense:
    """Root view and credible one-rival routes that could dislodge its holder."""

    view: Observation
    threats: tuple[RoadThreat, ...]
    _risks: dict = field(default_factory=dict, init=False, repr=False)

    def risk(self, state: ProjectedTurn) -> tuple[bool, int]:
        buildings = tuple(Building(b.vertex, b.owner) for b in state.buildings)
        roads = state.roads
        key = buildings, roads
        if key not in self._risks:
            remaining = []
            for threat in self.threats:
                played = _route_geometry(
                    self.view.board, buildings, roads, threat.rival, threat.roads, threat.cut
                )
                if played is None:
                    continue
                outcome = _outcome(
                    self.view, *played, threat.rival, threat.roads, threat.cut, threat.confidence
                )
                if outcome is not None:
                    remaining.append(outcome)
            self._risks[key] = _loss(remaining)
        return self._risks[key]


def assess_defense(view: Observation) -> RoadDefense | None:
    if (
        not _context_supported(view)
        or view.rules != _STANDARD
        or {p.player_id for p in view.players} != set(range(4))
        or len(view.players) != 4
        or not any(a.kind == "END_TURN" for a in view.legal_actions)
        or tuple(sorted(p.player_id for p in view.players if p.has_longest_road))
        != (view.player_id,)
    ):
        return None
    try:
        initial = _initial_projection(view)
    except _PublicContract:
        return None
    incident = Counter(
        v for r in view.roads if r.owner == view.player_id for v in view.board.edges[r.edge]
    )
    cut_targets = {v for v, degree in incident.items() if degree >= 2} - settlement_exclusion(
        view.board, view.buildings
    )
    own = next(p for p in view.players if p.player_id == view.player_id)
    road_counts = Counter(r.owner for r in view.roads)
    production = tuple(_per_roll(view, seat) for seat in range(len(view.players)))
    threats = []
    for enemy in view.players:
        if enemy.player_id == view.player_id:
            continue
        min_roads = max(1, own.longest_road + 1 - road_counts[enemy.player_id])
        cuts = _reachable_cuts(view, enemy, cut_targets)
        if not cuts and min_roads > min(MAX_RIVAL_ROADS, enemy.roads_left):
            continue
        funded = _funding(view, enemy, production, initial.bank_lower, min_roads, bool(cuts))
        threats.extend(_rival_routes(view, enemy, funded, cuts))
    return RoadDefense(view, tuple(threats))


def defense_evaluator(view: Observation) -> PositionEvaluator | None:
    """Subtract expected public award loss in the shared planner's score units."""
    defense = assess_defense(view)
    if defense is None or not defense.threats:
        return None

    def evaluate(root: Observation, state: ProjectedTurn, handcraft: int) -> int:
        if root is not view:
            raise ValueError("road defense score must be bound to its original root")
        return handcraft - defense.risk(state)[1]

    return evaluate


def _cost(step):
    return sum(PUBLIC_BUILD_COSTS[step.kind]) if step.kind in _BUILD_KINDS else sum(step.give) - 1


def minimum_defense(view: Observation, defense: RoadDefense | None = None) -> DefensePlan | None:
    """Search up to three actions for the fewest hand cards that cover the threat."""
    defense = assess_defense(view) if defense is None else defense
    if defense is None or defense.view is not view or not defense.threats:
        return None
    try:
        return _minimum_spend(view, defense)
    except (_GeometryCap, _PublicContract):
        return None


def _minimum_spend(view, defense):
    initial = _initial_projection(view)
    geometry = _Geometry(view, _Work(_CONFIG))
    shape = geometry.describe(initial)
    root_winning = _loss(defense.threats)[0]
    queue = []
    ordinal = count()
    for action in view.legal_actions:
        if action.kind not in _ALLOWED:
            continue
        state = _root_transition(view, initial, action, shape)
        if state is not None:
            step = PlannedStep(action.kind, action.target, action.give, action.receive)
            heappush(queue, (_cost(step), 1, next(ordinal), state, (step,), action))

    fallback = None
    seen = set()
    for _ in range(_MAX_DEFENSE_NODES):
        if not queue:
            break
        cost, depth, _, state, steps, action = heappop(queue)
        if state in seen:
            continue
        seen.add(state)
        urgent, penalty = defense.risk(state)
        if penalty == 0:
            return DefensePlan(action, steps, cost, "all")
        if root_winning and not urgent and fallback is None:
            fallback = DefensePlan(action, steps, cost, "winning_takeover")
        if depth >= MAX_DEFENSE_STEPS:
            continue
        shape = geometry.describe(state)
        for kind, targets, stock in (
            ("BUILD_ROAD", shape.edges, state.roads_left),
            ("BUILD_SETTLEMENT", shape.sites, state.settlements_left),
        ):
            if not stock:
                continue
            for target in targets:
                step = PlannedStep(kind, target)
                if (after := _transition(view, state, step, shape)) is not None:
                    heappush(
                        queue,
                        (
                            cost + _cost(step),
                            depth + 1,
                            next(ordinal),
                            after,
                            (*steps, step),
                            action,
                        ),
                    )
    return fallback


class RoadDefensePolicy:
    """Compare three held-award choices with the same guarded road economy."""

    def __init__(self, mode: str):
        if mode not in DEFENSE_MODES:
            raise ValueError(f"unknown Longest Road defense mode {mode}")
        self.mode = mode
        self.portfolio = OpeningPortfolio("road", win_guard=False, held_road_buffer=mode == "fixed")
        self.last_plan: DefensePlan | None = None

    def act(self, view: Observation) -> Action:
        self.last_plan = None
        if (winning := immediate_win_action(view)) is not None:
            return winning
        if self.mode == "minimum" and any(a.kind in _ALLOWED for a in view.legal_actions):
            self.last_plan = minimum_defense(view)
            if self.last_plan is not None:
                return self.last_plan.action
        return self.portfolio.act(view)
