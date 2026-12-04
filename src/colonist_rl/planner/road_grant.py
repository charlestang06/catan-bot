"""Play a fourth-seat resource grant order using only the focal player's public observation."""

from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..board import BoardSpec, RulesConfig
from ..contracts import (
    ZERO,
    Action,
    Building,
    Observation,
    ResourceBelief,
    ResourceVector,
    Road,
    TradeOffer,
    VisibleEvent,
)
from ..settlement_sites import settlement_exclusion
from ..successor_features import _second_setup_grant

if TYPE_CHECKING:
    from .policy import PlannerPolicy

_SEAT = 3
_SETTLE = "BUILD_INITIAL_SETTLEMENT"
_ROAD = "BUILD_INITIAL_ROAD"
Pair = tuple[tuple[int, int], tuple[int, int]]


@dataclass(frozen=True)
class GrantDecision:
    """The board vertices, attached road edges, and resources compared at setup."""

    stock_pair: Pair
    selected_pair: Pair
    stock_grant: ResourceVector
    reverse_grant: ResourceVector
    reversed: bool


def _menu(kind: str, targets: Iterable[int]) -> tuple[Action, ...]:
    # The corrected simulator's public contract orders original actions by repr.
    return tuple(sorted((Action(kind, target=t) for t in targets), key=repr))


def _settlement_menu(board: BoardSpec, buildings: tuple[Building, ...]) -> tuple[Action, ...]:
    blocked = settlement_exclusion(board, buildings)
    return _menu("BUILD_SETTLEMENT", (v for v in range(len(board.vertices)) if v not in blocked))


def _supported(view: Observation) -> bool:
    return (
        view.context.kind == _SETTLE
        and view.context.actor == view.context.turn_owner == view.player_id == _SEAT
        and view.rules == RulesConfig.standard()
        and view.schema_version == 1
        and view.board.version == "hex-v1"
        and (len(view.board.tiles), len(view.board.vertices), len(view.board.edges)) == (19, 54, 72)
        and sorted(b.owner for b in view.buildings if b.level == 1) == [0, 1, 2]
        and len(view.buildings) == 3
        and sorted(r.owner for r in view.roads) == [0, 1, 2]
        and tuple(p.player_id for p in view.players) == tuple(range(4))
        and all(not p.resource_count and not p.development_count for p in view.players)
        and view.hand == ZERO
        and view.legal_actions == _settlement_menu(view.board, view.buildings)
    )


def _advance(view: Observation, move: Action) -> Observation | None:
    """Project the next of the fourth seat's four deterministic public setup prompts."""
    actor = view.players[_SEAT]
    hand, bank, beliefs = view.hand, view.bank, view.beliefs
    buildings, roads = view.buildings, view.roads
    received = ZERO
    if view.context.kind == _SETTLE:
        if any(b.owner == _SEAT for b in buildings):
            received = _second_setup_grant(view, move.target)
            if received is None:
                return None
            hand = tuple(a + b for a, b in zip(hand, received, strict=True))
            if bank is not None:
                bank = tuple(a - b for a, b in zip(bank, received, strict=True))
            beliefs = tuple(
                ResourceBelief(_SEAT, tuple(map(float, hand)), hand, hand, (0.0,) * 5, True)
                if b.player_id == _SEAT
                else b
                for b in beliefs
            )
        actor = replace(
            actor,
            victory_points=actor.victory_points + 1,
            settlements_left=actor.settlements_left - 1,
            resource_count=sum(hand),
        )
        buildings = tuple(
            sorted((*buildings, Building(move.target, _SEAT)), key=lambda b: b.vertex)
        )
        taken = {r.edge for r in roads}
        legal = _menu(
            "BUILD_ROAD",
            (
                e
                for e, edge in enumerate(view.board.edges)
                if move.target in edge and e not in taken
            ),
        )
        kind = _ROAD
    else:
        # Only the FIRST road has another fourth-seat prompt. No seat or turn
        # advances when the snake reverses at the fourth player.
        assert not any(r.owner == _SEAT for r in roads)
        actor = replace(actor, roads_left=actor.roads_left - 1, longest_road=1)
        roads = tuple(sorted((*roads, Road(move.target, _SEAT)), key=lambda r: r.edge))
        legal = _settlement_menu(view.board, buildings)
        kind = _SETTLE
    ctx = replace(view.context, kind=kind, version=view.context.version + 1)
    event = VisibleEvent(
        ctx.version, move.kind, _SEAT, _SEAT if any(received) else None, receive=received
    )
    return replace(
        view,
        context=ctx,
        players=(*view.players[:_SEAT], actor),
        buildings=buildings,
        roads=roads,
        hand=hand,
        bank=bank,
        beliefs=beliefs,
        legal_actions=legal,
        events=(*view.events, event)[-64:],
    )


def _candidate(root: Observation, planner: PlannerPolicy, enabled: bool):
    """Get v8's exact two placements and resulting plan without changing the live planner."""
    projected = deepcopy(planner)
    view = root
    picks = []
    for step in range(4):
        move = projected._ordinary_act(view)
        picks.append(move.target)
        if step < 3:
            view = _advance(view, move)
            if view is None or not view.legal_actions:
                return None
    first, second = (picks[0], picks[1]), (picks[2], picks[3])
    original = _second_setup_grant(root, second[0])
    reverse = _second_setup_grant(root, first[0])
    if original is None or reverse is None:
        return None
    swap = bool(enabled and all(reverse[:2]) and not all(original[:2]))
    pair = (first, second)
    selected = (second, first) if swap else pair
    decision = GrantDecision(pair, selected, original, reverse, swap)
    sequence = []
    view = root
    for index, target in enumerate((*selected[0], *selected[1])):
        move = next((a for a in view.legal_actions if a.target == target), None)
        if move is None:
            return None
        sequence.append((view, move))
        if index < 3:
            view = _advance(view, move)
            if view is None:
                return None
    return decision, sequence, projected


class FourthSeatOpening:
    """Retain the verified setup sequence and its corresponding planner continuation."""

    def __init__(self, enabled=True):
        self.enabled = enabled
        self.road_grant_decision = None
        self.road_grant_fallback = False
        self._sequence = []
        self._continuation = None
        self._last = None

    def act(self, view: Observation, planner: PlannerPolicy) -> Action:
        if self._last is not None and view.context.version == self._last[0].context.version:
            previous, move = self._last
            if view == previous:
                return next(a for a in view.legal_actions if a == move)
        if self.road_grant_decision is None and _supported(view):
            candidate = _candidate(view, planner, self.enabled)
            if candidate is not None:
                self.road_grant_decision, schedule, projected = candidate
                if self.road_grant_decision.reversed:
                    self._sequence = schedule
                    self._continuation = projected
        # Keep v8 current on real observations in case a projected prompt is
        # unsupported. On ordinary grants it remains the sole acting policy.
        ordinary = planner._ordinary_act(view)
        if not self._sequence:
            return ordinary
        expected, move = self._sequence[0]
        if view != expected:
            self._sequence = []
            self._continuation = None
            self.road_grant_fallback = True
            return ordinary
        actual = next(a for a in view.legal_actions if a == move)
        self._last = (view, actual)
        self._sequence.pop(0)
        if not self._sequence:
            # Both orders now have the same two real homes and roads. Preserve
            # v8's original named destination, as in the measured archive.
            self._adopt(planner, self._continuation)
            self._continuation = None
        return actual

    def _adopt(self, planner: PlannerPolicy, projected: PlannerPolicy) -> None:
        # Install the fully projected planner state, retaining the real setup journal.
        planner.__dict__.update(vars(projected))
        planner._grant_opening = self


class RoadGrantPlanner(FourthSeatOpening):
    """Standalone grant policy wrapping an explicitly supplied ordinary planner."""

    def __init__(self, enabled: bool = True, *, planner: PlannerPolicy | None = None):
        from .policy import PlannerPolicy

        super().__init__(enabled)
        self.stock = planner if planner is not None else PlannerPolicy(fourth_seat_road_grant=False)

    def _adopt(self, planner, projected):
        self.stock = projected

    def act(self, view: Observation) -> Action:
        return super().act(view, self.stock)

    def propose(self, view: Observation) -> TradeOffer | None:
        return self.stock.propose(view)

    @property
    def identity(self):
        suffix = "+fourth-seat-road-grant"
        base = self.stock.identity.replace(suffix, "")
        return base + suffix if self.enabled else base

    @property
    def trade_identity(self):
        return self.stock.trade_identity

    @property
    def destination_plan(self):
        return self.stock.destination_plan

    @property
    def waiting_cost_decision(self):
        return self.stock.waiting_cost_decision

    @property
    def opening_urgency_decision(self):
        return self.stock.opening_urgency_decision

    def building_point_ceiling(self, view):
        return self.stock.building_point_ceiling(view)
