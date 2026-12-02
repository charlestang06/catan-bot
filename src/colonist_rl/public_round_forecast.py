"""Public fixed-board production option for a bank-trade versus END experiment.

The four-roll model is a proxy. It never samples future hidden state or treats
projected actions as certified future menus.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace
from functools import lru_cache
from time import perf_counter_ns

import numpy as np

from .board import RulesConfig
from .consequences import PUBLIC_BUILD_COSTS
from .contracts import RESOURCES, Action, Observation, ResourceVector, TradeOffer
from .public_turn_planner import (
    PlannedStep,
    ProjectedTurn,
    PublicTurnPlannerPolicy,
    TurnPlan,
    _context_supported,
    _Geometry,
    _GeometryCap,
    _initial_projection,
    _PublicContract,
    _root_transition,
    _score,
    _Shape,
    _Work,
)

DICE_WEIGHTS = (1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1)
TOTAL_ROLL_WEIGHT = 36**4
_POINT_KINDS = ("BUILD_CITY", "BUILD_SETTLEMENT")
_OPTION_CREDIT_MICRO = 50_000_000
_TRADE_MARGIN_MICRO = 10_000_000
_SCENARIO_BATCH_SIZE = 16
_MAX_STANDARD_ENDPOINT_SCENARIOS = 42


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


class PublicRoundOptionPolicy:
    """Opt-in original-root bank versus END comparison after raw END fallback."""

    def __init__(
        self,
        parent: PublicTurnPlannerPolicy,
        *,
        mode: str,
        enabled: bool = True,
    ):
        if mode not in ("static", "forecast"):
            raise ValueError("mode must be static or forecast")
        if type(enabled) is not bool:
            raise ValueError("enabled must be a bool")
        self.parent = parent
        self.mode = mode
        self.enabled = enabled
        self._last_turn_key: tuple[int, int] | None = None
        self._intervened_this_turn = False
        self.last_diagnostics: dict = {}

    def plan(self, view: Observation) -> TurnPlan:
        parent_plan = self.parent.plan(view)
        diagnostics = {
            "enabled": self.enabled,
            "mode": self.mode,
            "status": "ineligible_parent",
            "parent_reason": parent_plan.reason,
            "parent_root_index": parent_plan.root_index,
            "parent_kind": parent_plan.first_action.kind,
            "candidate_root_indices": [],
            "candidate_roots": [],
            "selected_root_index": parent_plan.root_index,
            "wrapper_geometry_visits": 0,
            "wrapper_time_ns": 0,
            "margin_micro": _TRADE_MARGIN_MICRO,
            "option_credit_micro": _OPTION_CREDIT_MICRO,
        }
        self.last_diagnostics = diagnostics
        turn_key = (view.player_id, view.context.turn_number)
        if turn_key != self._last_turn_key:
            self._last_turn_key = turn_key
            self._intervened_this_turn = False

        def abstain(status: str) -> TurnPlan:
            diagnostics["status"] = status
            return parent_plan

        if not self.enabled:
            return abstain("disabled")
        if self.parent.evaluator is not None:
            return abstain("evaluator_configured")
        if (
            parent_plan.reason != "insufficient_gain"
            or parent_plan.first_action.kind != "END_TURN"
            or parent_plan.search_stop not in ("empty_beam", "depth_limit")
        ):
            return abstain("ineligible_parent")
        if (
            type(parent_plan.root_index) is not int
            or not 0 <= parent_plan.root_index < len(view.legal_actions)
            or view.legal_actions[parent_plan.root_index] is not parent_plan.first_action
        ):
            return abstain("parent_root_mismatch")
        if self._intervened_this_turn:
            return abstain("turn_guard")
        if not _context_supported(view):
            return abstain("unsupported_context")
        if view.rules != RulesConfig.standard():
            return abstain("unsupported_rules")
        if any(
            port.ratio not in (2, 3, 4)
            or port.resource not in (None, *RESOURCES)
            for port in view.board.ports
        ):
            return abstain("public_contract_mismatch")
        roots = [
            (index, action)
            for index, action in enumerate(view.legal_actions)
            if action.kind in ("END_TURN", "MARITIME_TRADE")
        ]
        if sum(action.kind == "END_TURN" for _, action in roots) != 1:
            return abstain("ambiguous_end")
        if not any(action.kind == "MARITIME_TRADE" for _, action in roots):
            return abstain("no_bank_trade")
        if parent_plan.root_index != next(
            index for index, action in roots if action.kind == "END_TURN"
        ):
            return abstain("parent_end_mismatch")
        if 2 * len(roots) > _MAX_STANDARD_ENDPOINT_SCENARIOS:
            return abstain("too_many_public_roots")
        diagnostics["candidate_root_indices"] = [index for index, _ in roots]
        start = perf_counter_ns()
        work = _Work(self.parent.config)
        try:
            initial = _initial_projection(view)
            base_lower, base_upper = public_bank_bounds(view, initial)
            geometry = _Geometry(view, work)
            initial_shape = geometry.describe(initial)
            rows = []
            scenarios = []
            for index, action in roots:
                projected = _root_transition(view, initial, action, initial_shape)
                if projected is None:
                    return abstain("root_projection_mismatch")
                shape = geometry.describe(projected)
                static_score = _score(view, projected, shape)
                delta = tuple(
                    give - receive
                    for give, receive in zip(action.give, action.receive)
                )
                lower = tuple(base_lower[i] + delta[i] for i in range(5))
                upper = tuple(base_upper[i] + delta[i] for i in range(5))
                if any(
                    not 0 <= lower[i] <= upper[i] <= view.rules.bank_resources[i]
                    or lower[i] < projected.bank_lower[i]
                    or upper[i] > projected.bank_upper[i]
                    for i in range(5)
                ):
                    return abstain("bank_projection_mismatch")
                if self.mode == "forecast":
                    scenarios.extend(((projected, shape, lower), (projected, shape, upper)))
                rows.append({
                    "index": index,
                    "kind": action.kind,
                    "static_score_micro": static_score,
                })
            masses = (
                resourcewise_point_affordability_masses(view, scenarios)
                if self.mode == "forecast"
                else (0,) * (2 * len(rows))
            )
            for position, row in enumerate(rows):
                low_mass, high_mass = masses[2 * position : 2 * position + 2]
                static_score = row["static_score_micro"]
                row.update({
                    "low_mass": low_mass,
                    "high_mass": high_mass,
                    "low_score_micro": (
                        static_score
                        + _OPTION_CREDIT_MICRO * low_mass // TOTAL_ROLL_WEIGHT
                    ),
                    "high_score_micro": (
                        static_score
                        + _OPTION_CREDIT_MICRO * high_mass // TOTAL_ROLL_WEIGHT
                    ),
                })
        except (_GeometryCap, _PublicContract, StopIteration):
            return abstain("public_projection_error")
        finally:
            diagnostics["wrapper_geometry_visits"] = work.geometry_visits
            diagnostics["wrapper_time_ns"] = perf_counter_ns() - start
        diagnostics["candidate_roots"] = rows
        end = next(row for row in rows if row["kind"] == "END_TURN")
        trades = [row for row in rows if row["kind"] == "MARITIME_TRADE"]

        def best(score_key: str) -> dict:
            return max(trades, key=lambda row: (row[score_key], -row["index"]))

        if self.mode == "static":
            selected = best("static_score_micro")
            if (
                selected["static_score_micro"] - end["static_score_micro"]
                < _TRADE_MARGIN_MICRO
            ):
                return abstain("insufficient_gain")
            selected_score = selected["static_score_micro"]
            before_score = end["static_score_micro"]
        else:
            low = best("low_score_micro")
            high = best("high_score_micro")
            if low["index"] != high["index"]:
                return abstain("ambiguous_bank")
            low_gain = low["low_score_micro"] - end["low_score_micro"]
            high_gain = high["high_score_micro"] - end["high_score_micro"]
            if (low_gain >= _TRADE_MARGIN_MICRO) != (
                high_gain >= _TRADE_MARGIN_MICRO
            ):
                return abstain("ambiguous_bank")
            if low_gain < _TRADE_MARGIN_MICRO:
                return abstain("insufficient_gain")
            selected = low
            selected_score = low["low_score_micro"]
            before_score = end["low_score_micro"]
        action: Action = view.legal_actions[selected["index"]]
        if action.kind != "MARITIME_TRADE":
            return abstain("selected_kind_mismatch")
        self._intervened_this_turn = True
        status = f"public_round_{self.mode}_trade"
        diagnostics.update(status=status, selected_root_index=selected["index"])
        return replace(
            parent_plan,
            first_action=action,
            root_index=selected["index"],
            steps=(PlannedStep(action.kind, action.target, action.give, action.receive),),
            score_before_micro=before_score,
            score_after_micro=selected_score,
            reason=status,
        )

    def act(self, view: Observation) -> Action:
        return self.plan(view).first_action

    def propose(self, view: Observation) -> TradeOffer | None:
        return self.parent.propose(view)


@lru_cache(maxsize=1)
def _ordered_roll_sequences() -> tuple[np.ndarray, np.ndarray]:
    """All 11^4 ordered dice totals and exact independent 2d6 weight products."""
    sequences = np.indices((11, 11, 11, 11), dtype=np.int8).reshape(4, -1)
    weights = np.prod(
        np.asarray(DICE_WEIGHTS, dtype=np.int64)[sequences],
        axis=0,
        dtype=np.int64,
    )
    sequences.flags.writeable = False
    weights.flags.writeable = False
    return sequences, weights


def batch_point_affordability_masses(
    view: Observation,
    scenarios: Sequence[tuple[ProjectedTurn, _Shape, ResourceVector]],
) -> tuple[int, ...]:
    """Exact scalar-equivalent masses for public fixed-board endpoint scenarios.

    Root states may have different hands/bank endpoints and point-piece stock;
    their fixed public buildings must agree. At most 16 scenarios are held in
    each vectorized temporary array.
    """
    if not scenarios:
        return ()
    buildings = scenarios[0][0].buildings
    if any(state.buildings != buildings for state, _, _ in scenarios):
        raise ValueError("batch scenarios must share fixed public buildings")
    if any(
        len(bank) != 5 or any(type(count) is not int or count < 0 for count in bank)
        for _, _, bank in scenarios
    ):
        raise ValueError("bank endpoints must be five nonnegative counts")
    if any(
        any(count > 32_767 for count in (*state.hand, *bank))
        for state, _, bank in scenarios
    ):
        raise ValueError("scenario counts exceed integer batch range")

    rolls, weights = _ordered_roll_sequences()
    roll_count = len(weights)
    demands = np.asarray(
        _public_roll_demands(view.board, buildings, view.robber_tile, view.player_id),
        dtype=np.int16,
    )
    total_by_roll = tuple(demands[rolls[t], 0, :] for t in range(4))
    own_by_roll = tuple(demands[rolls[t], 1, :] for t in range(4))
    city_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_CITY"], dtype=np.int16)
    settlement_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], dtype=np.int16)
    result: list[int] = []

    for start in range(0, len(scenarios), _SCENARIO_BATCH_SIZE):
        chunk = scenarios[start : start + _SCENARIO_BATCH_SIZE]
        city_enabled = np.asarray(
            [
                state.cities_left > 0 and bool(shape.cities)
                for state, shape, _ in chunk
            ],
            dtype=np.bool_,
        )
        settlement_enabled = np.asarray(
            [
                state.settlements_left > 0 and bool(shape.sites)
                for state, shape, _ in chunk
            ],
            dtype=np.bool_,
        )
        caps = np.asarray(
            [
                tuple(
                    max(
                        city_cost[i] if city_enabled[j] else 0,
                        settlement_cost[i] if settlement_enabled[j] else 0,
                    )
                    for i in range(5)
                )
                for j in range(len(chunk))
            ],
            dtype=np.int16,
        )
        initial_hand = np.asarray([state.hand for state, _, _ in chunk], dtype=np.int16)
        initial_bank = np.asarray([bank for _, _, bank in chunk], dtype=np.int16)
        held = np.broadcast_to(
            np.minimum(initial_hand, caps)[:, None, :],
            (len(chunk), roll_count, 5),
        ).copy()
        stock = np.broadcast_to(
            initial_bank[:, None, :], (len(chunk), roll_count, 5)
        ).copy()
        for t in range(4):
            demand = total_by_roll[t][None, :, :]
            own = own_by_roll[t][None, :, :]
            paid = stock >= demand
            stock -= np.where(paid, demand, 0)
            held += np.where(paid, own, 0)
            np.minimum(held, caps[:, None, :], out=held)
        affordable = (
            np.all(held >= city_cost, axis=2) & city_enabled[:, None]
        ) | (
            np.all(held >= settlement_cost, axis=2) & settlement_enabled[:, None]
        )
        result.extend(int(value) for value in affordable.astype(np.int64) @ weights)
    return tuple(result)


def resourcewise_point_affordability_masses(
    view: Observation,
    scenarios: Sequence[tuple[ProjectedTurn, _Shape, ResourceVector]],
) -> tuple[int, ...]:
    """Exact four-roll masses, reusing each resource's public bank trajectory.

    All resources see the same ordered dice sequence index. Their bank payout
    histories can still be computed separately because shortage for a resource
    depends only on its own stock and all-player demand for that resource.
    """
    if not scenarios:
        return ()
    if len(scenarios) > _MAX_STANDARD_ENDPOINT_SCENARIOS:
        raise ValueError("more than 42 endpoint scenarios")
    buildings = scenarios[0][0].buildings
    if any(state.buildings != buildings for state, _, _ in scenarios):
        raise ValueError("batch scenarios must share fixed public buildings")
    if any(
        len(bank) != 5 or any(type(count) is not int or count < 0 for count in bank)
        for _, _, bank in scenarios
    ):
        raise ValueError("bank endpoints must be five nonnegative counts")
    if any(
        any(count > 32_767 for count in (*state.hand, *bank))
        for state, _, bank in scenarios
    ):
        raise ValueError("scenario counts exceed integer batch range")

    city_enabled = np.asarray(
        [state.cities_left > 0 and bool(shape.cities) for state, shape, _ in scenarios],
        dtype=np.bool_,
    )
    settlement_enabled = np.asarray(
        [
            state.settlements_left > 0 and bool(shape.sites)
            for state, shape, _ in scenarios
        ],
        dtype=np.bool_,
    )
    if not (np.any(city_enabled) or np.any(settlement_enabled)):
        return (0,) * len(scenarios)

    rolls, weights = _ordered_roll_sequences()
    roll_count = len(weights)
    demands = np.asarray(
        _public_roll_demands(view.board, buildings, view.robber_tile, view.player_id),
        dtype=np.int16,
    )
    # The seventh total has zero public demand, so it changes neither stock
    # nor hand. This is identical to the scalar model's explicit seven branch.
    ordered_demands = demands[rolls]
    initial_hand = np.asarray([state.hand for state, _, _ in scenarios], dtype=np.int16)
    initial_bank = np.asarray([bank for _, _, bank in scenarios], dtype=np.int16)
    city_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_CITY"], dtype=np.int16)
    settlement_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], dtype=np.int16)
    city_possible = np.broadcast_to(
        city_enabled[:, None], (len(scenarios), roll_count)
    ).copy()
    settlement_possible = np.broadcast_to(
        settlement_enabled[:, None], (len(scenarios), roll_count)
    ).copy()

    for resource in range(5):
        unique_stock, scenario_stock_index = np.unique(
            initial_bank[:, resource], return_inverse=True
        )
        stock = np.broadcast_to(
            unique_stock[:, None], (len(unique_stock), roll_count)
        ).copy()
        own_production = np.zeros_like(stock)
        for turn in range(4):
            total_demand = ordered_demands[turn, :, 0, resource][None, :]
            own_demand = ordered_demands[turn, :, 1, resource][None, :]
            paid = stock >= total_demand
            stock -= np.where(paid, total_demand, 0)
            own_production += np.where(paid, own_demand, 0)

        # Compare each scenario's required new production with the trajectory
        # for its public initial stock. This avoids allocating a full stock
        # trajectory for every endpoint while retaining aligned dice indices.
        production = own_production[scenario_stock_index]
        city_missing = np.maximum(city_cost[resource] - initial_hand[:, resource], 0)
        settlement_missing = np.maximum(
            settlement_cost[resource] - initial_hand[:, resource], 0
        )
        city_possible &= production >= city_missing[:, None]
        settlement_possible &= production >= settlement_missing[:, None]

    affordable = city_possible | settlement_possible
    return tuple(int(value) for value in affordable.astype(np.int64) @ weights)
