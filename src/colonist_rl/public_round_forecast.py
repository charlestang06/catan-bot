"""Public fixed-board production option for a bank-trade versus END experiment.

The four-roll model is a proxy. It never samples future hidden state or treats
projected actions as certified future menus.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
from time import perf_counter_ns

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
        diagnostics["candidate_root_indices"] = [index for index, _ in roots]
        start = perf_counter_ns()
        work = _Work(self.parent.config)
        try:
            initial = _initial_projection(view)
            base_lower, base_upper = public_bank_bounds(view, initial)
            geometry = _Geometry(view, work)
            initial_shape = geometry.describe(initial)
            rows = []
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
                    low_mass = point_affordability_mass(view, projected, shape, lower)
                    high_mass = point_affordability_mass(view, projected, shape, upper)
                else:
                    low_mass = high_mass = 0
                rows.append({
                    "index": index,
                    "kind": action.kind,
                    "static_score_micro": static_score,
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
