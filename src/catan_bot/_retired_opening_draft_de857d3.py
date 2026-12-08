"""Public-only setup lookahead over the settlement snake draft."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, replace

from .board import BoardSpec, RulesConfig
from .contracts import RESOURCES, Action, Observation, ResourceVector, TradeOffer
from .public_turn_planner import PublicTurnPlannerPolicy, TurnPlan

_ORDER = (0, 1, 2, 3, 3, 2, 1, 0)
_WEIGHTS = (1.0, 1.05, 0.85, 1.4, 1.25)
_CITY: ResourceVector = (0, 0, 0, 2, 3)
_EXPANSION: ResourceVector = (2, 2, 1, 1, 0)
_DEVELOPMENT: ResourceVector = (0, 0, 1, 1, 1)
_ROOT_CAP = 12
_TRACES = 16
_ROLLS = 20


def legal_setup_sites(board: BoardSpec, occupied_vertices: tuple[int, ...]) -> tuple[int, ...]:
    """Vertices permitted by the setup distance rule on a projected board."""
    occupied = set(occupied_vertices)
    blocked = occupied.copy()
    for a, b in board.edges:
        if a in occupied:
            blocked.add(b)
        if b in occupied:
            blocked.add(a)
    return tuple(v for v in range(len(board.vertices)) if v not in blocked)


def bank_affordable(
    hand: ResourceVector, recipe: ResourceVector, ratios: tuple[int, int, int, int, int]
) -> bool:
    """Whether bank trades can fund a recipe from surplus, assuming available stock."""
    deficits = sum(max(0, need - have) for have, need in zip(hand, recipe))
    blocks = sum(max(0, have - need) // ratio for have, need, ratio in zip(hand, recipe, ratios))
    return blocks >= deficits


class _BoardForecast:
    def __init__(self, board: BoardSpec, seed: int):
        self.board = board
        self.neighbors = [set() for _ in board.vertices]
        for a, b in board.edges:
            self.neighbors[a].add(b)
            self.neighbors[b].add(a)
        self.tiles_at = [[] for _ in board.vertices]
        for tile, vertices in zip(board.tiles, board.tile_vertices):
            for vertex in vertices:
                self.tiles_at[vertex].append(tile)
        self.pips = []
        self.resource_pips = []
        self.h_scores = []
        for tiles in self.tiles_at:
            amounts = [0] * 5
            coverage = set()
            for tile in tiles:
                if tile.number:
                    index = RESOURCES.index(tile.resource)
                    pip = 6 - abs(7 - tile.number)
                    amounts[index] += pip
                    coverage.add(tile.resource)
            self.resource_pips.append(tuple(amounts))
            self.pips.append(sum(amounts))
            self.h_scores.append(
                sum(pip * weight for pip, weight in zip(amounts, _WEIGHTS)) + 1.4 * len(coverage)
            )
        public_board = json.dumps(asdict(board), sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(f"{seed}:{public_board}".encode()).digest()
        rng = random.Random(int.from_bytes(digest, "big"))
        self.traces = tuple(
            tuple(rng.randrange(1, 7) + rng.randrange(1, 7) for _ in range(_ROLLS))
            for _ in range(_TRACES)
        )

    def h_pick(self, occupied: tuple[int, ...]) -> int:
        sites = legal_setup_sites(self.board, occupied)
        return max(sites, key=lambda vertex: (self.h_scores[vertex], -vertex))

    def ratios(self, first: int, second: int) -> tuple[int, int, int, int, int]:
        ratios = [4] * 5
        for port in self.board.ports:
            if first not in port.vertices and second not in port.vertices:
                continue
            if port.resource is None:
                ratios = [min(ratio, port.ratio) for ratio in ratios]
            else:
                index = RESOURCES.index(port.resource)
                ratios[index] = min(ratios[index], port.ratio)
        return tuple(ratios)  # type: ignore[return-value]

    def _expansion_possible(self, first: int, second: int, occupied: tuple[int, ...]) -> bool:
        sites = set(legal_setup_sites(self.board, occupied))
        return any(
            site in sites
            for home in (first, second)
            for neighbor in self.neighbors[home]
            for site in self.neighbors[neighbor]
        )

    def pair_value(self, first: int, second: int, occupied: tuple[int, ...]) -> float:
        """Area under early recipe-affordability curves on shared public dice traces."""
        starting = [0] * 5
        per_roll = [[0] * 5 for _ in range(13)]
        for vertex in (first, second):
            for tile in self.tiles_at[vertex]:
                if not tile.number:
                    continue
                index = RESOURCES.index(tile.resource)
                per_roll[tile.number][index] += 1
                if vertex == second:
                    starting[index] += 1
        ratios = self.ratios(first, second)
        expansion = self._expansion_possible(first, second, occupied)
        total = 0.0
        for trace in self.traces:
            hand = starting.copy()
            for turn in range(_ROLLS + 1):
                hand_vector = tuple(hand)
                discount = 1 / (1 + 0.05 * turn)
                if bank_affordable(hand_vector, _CITY, ratios):
                    total += discount
                if expansion and bank_affordable(hand_vector, _EXPANSION, ratios):
                    total += discount
                if bank_affordable(hand_vector, _DEVELOPMENT, ratios):
                    total += 0.25 * discount
                if turn < _ROLLS:
                    delta = per_roll[trace[turn]]
                    for index in range(5):
                        hand[index] += delta[index]
        return total / _TRACES

    def road_opportunity(
        self, edge: int, own: tuple[int, ...], occupied: tuple[int, ...], used_roads: set[int]
    ) -> int:
        legal = set(legal_setup_sites(self.board, occupied))
        a, b = self.board.edges[edge]
        far = (b if a in own else a) if (a in own) != (b in own) else None
        if far is None:
            return 0
        edge_ids = {tuple(sorted(pair)): i for i, pair in enumerate(self.board.edges)}
        return max(
            (
                self.pips[site]
                for site in self.neighbors[far]
                if site in legal and edge_ids[tuple(sorted((far, site)))] not in used_roads
            ),
            default=0,
        )


def _finish_opponents(
    forecast: _BoardForecast, placements: list[tuple[int, int]], start: int, own: int
) -> list[tuple[int, int]]:
    completed = placements.copy()
    for slot in range(start, len(_ORDER)):
        player = _ORDER[slot]
        if player == own:
            raise ValueError("own second settlement was not chosen")
        target = forecast.h_pick(tuple(vertex for vertex, _ in completed))
        completed.append((target, player))
    return completed


def _finish_with_best_second(
    forecast: _BoardForecast, placements: list[tuple[int, int]], start: int, own: int
) -> tuple[float, list[tuple[int, int]]]:
    pending = placements.copy()
    slot = start
    while slot < len(_ORDER) and _ORDER[slot] != own:
        target = forecast.h_pick(tuple(vertex for vertex, _ in pending))
        pending.append((target, _ORDER[slot]))
        slot += 1
    if slot == len(_ORDER):
        own_sites = [vertex for vertex, player in pending if player == own]
        if len(own_sites) != 2:
            raise ValueError("draft lacks two own settlements")
        value = forecast.pair_value(
            own_sites[0], own_sites[1], tuple(vertex for vertex, _ in pending)
        )
        return value, pending
    if len([1 for _, player in pending if player == own]) != 1:
        raise ValueError("draft has an unexpected own settlement count")
    best_value = float("-inf")
    best_final = None
    for second in legal_setup_sites(forecast.board, tuple(vertex for vertex, _ in pending)):
        continuation = _finish_opponents(forecast, [*pending, (second, own)], slot + 1, own)
        own_sites = [vertex for vertex, player in continuation if player == own]
        value = forecast.pair_value(
            own_sites[0], own_sites[1], tuple(vertex for vertex, _ in continuation)
        )
        if value > best_value or (
            value == best_value
            and (best_final is None or second < [v for v, p in best_final if p == own][-1])
        ):
            best_value, best_final = value, continuation
    if best_final is None:
        raise ValueError("draft has no second settlement")
    return best_value, best_final


def _first_roots(
    view: Observation, forecast: _BoardForecast, fallback: Action
) -> tuple[Action, ...]:
    actions = tuple(action for action in view.legal_actions if action.kind == "BUILD_SETTLEMENT")
    ranked = sorted(actions, key=lambda a: (-forecast.h_scores[a.target], a.target))
    chosen = list(ranked[:_ROOT_CAP])
    for index in range(5):
        resource_best = max(
            actions,
            key=lambda a: (
                forecast.resource_pips[a.target][index],
                forecast.h_scores[a.target],
                -a.target,
            ),
        )
        if resource_best not in chosen:
            chosen.append(resource_best)
    if fallback not in chosen:
        chosen.append(fallback)
    return tuple(chosen)


def _plan_result(
    base: TurnPlan, view: Observation, index: int, before: float, after: float, nodes: int
) -> TurnPlan:
    return replace(
        base,
        first_action=view.legal_actions[index],
        root_index=index,
        steps=(),
        score_before_micro=round(before * 1_000_000),
        score_after_micro=round(after * 1_000_000),
        nodes=nodes,
        geometry_visits=0,
        reason="opening_draft_search",
        search_stop="complete",
        search_diagnostics=None,
    )


class OpeningDraftPolicy:
    """Opt-in opening search followed by the unchanged public turn planner."""

    def __init__(self, *, seed: int = 11, parent: PublicTurnPlannerPolicy | None = None):
        self.seed = seed
        self.parent = parent or PublicTurnPlannerPolicy()

    def plan(self, view: Observation) -> TurnPlan:
        base = self.parent.plan(view)
        phase = view.context.kind
        if phase not in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            return base
        if view.rules != RulesConfig.standard() or len(view.players) != 4:
            return base
        if phase == "BUILD_INITIAL_ROAD" and len(view.buildings) not in range(1, 9):
            return base
        if phase == "BUILD_INITIAL_SETTLEMENT" and len(view.buildings) >= len(_ORDER):
            return base
        if phase == "BUILD_INITIAL_SETTLEMENT":
            if _ORDER[len(view.buildings)] != view.player_id:
                return base
            if any(action.kind != "BUILD_SETTLEMENT" for action in view.legal_actions):
                return base
        elif any(action.kind != "BUILD_ROAD" for action in view.legal_actions):
            return base
        if not view.legal_actions or any(b.level != 1 for b in view.buildings):
            return base
        forecast = _BoardForecast(view.board, self.seed)
        placements = [(b.vertex, b.owner) for b in view.buildings]
        occupied = tuple(vertex for vertex, _ in placements)
        if phase == "BUILD_INITIAL_SETTLEMENT":
            if {action.target for action in view.legal_actions} != set(
                legal_setup_sites(view.board, occupied)
            ):
                return base
            first_pick = not any(owner == view.player_id for _, owner in placements)
            roots = (
                _first_roots(view, forecast, base.first_action)
                if first_pick
                else view.legal_actions
            )
            values = {}
            for action in roots:
                value, _ = _finish_with_best_second(
                    forecast,
                    [*placements, (action.target, view.player_id)],
                    len(placements) + 1,
                    view.player_id,
                )
                values[action] = value
            before = values[base.first_action]
            chosen = max(roots, key=lambda action: (values[action], -action.target))
            after = values[chosen]
            if after < before + 0.25:
                return base
            index = next(i for i, action in enumerate(view.legal_actions) if action is chosen)
            return _plan_result(base, view, index, before, after, len(roots))
        if _ORDER[len(placements) - 1] != view.player_id:
            return base
        _, future = _finish_with_best_second(forecast, placements, len(placements), view.player_id)
        final_occupied = tuple(vertex for vertex, _ in future)
        own = tuple(vertex for vertex, player in future if player == view.player_id)
        used_roads = {road.edge for road in view.roads}
        values = {
            action: forecast.road_opportunity(action.target, own, final_occupied, used_roads)
            for action in view.legal_actions
        }
        before = values[base.first_action]
        chosen = max(view.legal_actions, key=lambda action: (values[action], -action.target))
        after = values[chosen]
        if after < before + 1:
            return base
        index = next(i for i, action in enumerate(view.legal_actions) if action is chosen)
        return _plan_result(base, view, index, before, after, len(view.legal_actions))

    def act(self, view: Observation) -> Action:
        return self.plan(view).first_action

    def propose(self, view: Observation) -> TradeOffer | None:
        return self.parent.propose(view)
