"""Public proofs of same-turn wins under the corrected standard Catan rules.

A proof covers only maritime trades and paid builds. The search can terminate
at a fixed work budget, so a missing proof is a request to use the parent.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, replace

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Observation, ResourceVector
from .public_turn_planner import (
    PlannedStep,
    ProjectedTurn,
    _context_supported,
    _future_certainly_invalid,
    _PublicContract,
    _transition,
)
from .race_to_ten import RaceToTenPolicy, _as_intention, _as_step, _PublicRace, _vector

_BUILD = ("BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD")
_DETERMINISTIC = frozenset((*_BUILD, "MARITIME_TRADE"))
_ROAD_COST = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
_SETTLEMENT_COST = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
_CITY_COST = PUBLIC_BUILD_COSTS["BUILD_CITY"]
_MAX_NODES = 1536
_PLENTY = "PLAY_YEAR_OF_PLENTY"
_PLENTY_INDEX = DEVELOPMENT_CARDS.index("YEAR_OF_PLENTY")


@dataclass(frozen=True)
class _Position:
    state: ProjectedTurn
    holder: int | None


@dataclass(frozen=True)
class TurnWinProof:
    route: tuple[Action, ...]
    _after_root: _Position

    @property
    def action(self) -> Action:
        return self.route[0]


@dataclass(frozen=True)
class TurnWinSearch:
    proof: TurnWinProof | None
    status: str
    nodes: int = 0


@dataclass(frozen=True)
class TurnWinDecision:
    action: Action
    reason: str
    route: tuple[Action, ...] = ()
    search_status: str = "not_searched"
    nodes: int = 0


def _supports_proof(view: Observation, *, allow_year_of_plenty: bool = False) -> bool:
    if not _context_supported(view) or view.rules != RulesConfig.standard():
        return False
    if len(view.players) != 4 or {player.player_id for player in view.players} != set(range(4)):
        return False
    if len(view.development) != len(DEVELOPMENT_CARDS):
        return False
    if not view.rules.victory_points - 3 <= view.own_victory_points < view.rules.victory_points:
        return False
    if any(
        port.ratio not in (2, 3, 4) or port.resource not in (None, *RESOURCES)
        for port in view.board.ports
    ):
        return False
    if sum(player.has_longest_road for player in view.players) > 1:
        return False
    return any(
        action.kind in _DETERMINISTIC
        or action.kind == "PLAY_KNIGHT_CARD"
        or (allow_year_of_plenty and action.kind == _PLENTY)
        for action in view.legal_actions
    )


def _public_turn(view: Observation, *, allow_year_of_plenty: bool = False) -> _PublicRace | None:
    if not _supports_proof(view, allow_year_of_plenty=allow_year_of_plenty):
        return None
    try:
        return _PublicRace(view)
    except _PublicContract:
        return None


def _immediate_win(turn: _PublicRace) -> TurnWinProof | None:
    # The race teacher also handles Knight and free-road immediate wins in
    # contexts outside the paid-build search. A Knight never enters a suffix.
    win = turn.guaranteed_root()
    if win is None:
        return None
    action, _ = win
    return TurnWinProof((action,), _Position(turn.initial, turn.holder))


def _project(turn: _PublicRace, position: _Position, step: PlannedStep) -> _Position | None:
    state = position.state
    after = _transition(turn.view, state, step, turn._geometry(state.buildings, state.roads))
    if after is None:
        return None
    return _Position(after, turn._award_after(after, position.holder, step.kind))


def _winning_paid_build(turn: _PublicRace, prior: _Position) -> Action | None:
    state = prior.state
    shape = turn._geometry(state.buildings, state.roads)
    for kind, stock, targets in (
        ("BUILD_CITY", state.cities_left, shape.cities),
        ("BUILD_SETTLEMENT", state.settlements_left, shape.sites),
        ("BUILD_ROAD", state.roads_left, shape.edges),
    ):
        if stock <= 0 or any(
            held < cost for held, cost in zip(state.hand, PUBLIC_BUILD_COSTS[kind], strict=True)
        ):
            continue
        for target in targets:
            step = PlannedStep(kind, target)
            after = _project(turn, prior, step)
            if after is not None and turn.points(after.state, after.holder) >= turn.target:
                return _as_intention(step)
    return None


def find_year_of_plenty_finish(view: Observation) -> tuple[Action, Action] | None:
    """Find an executable card draw that guarantees one winning paid build."""
    if view.context.has_played_development_card or not any(
        action.kind == _PLENTY for action in view.legal_actions
    ):
        return None
    turn = _public_turn(view, allow_year_of_plenty=True)
    if turn is None or not view.development[_PLENTY_INDEX]:
        return None
    state = turn.initial
    draw_count = min(2, sum(view.rules.bank_resources) - sum(p.resource_count for p in view.players))
    for action in view.legal_actions:
        if (
            action.kind != _PLENTY
            or action.resource not in RESOURCES
            or action.second_resource not in (None, *RESOURCES)
        ):
            continue
        selected = (action.resource, action.second_resource)
        draw = tuple(selected.count(resource) for resource in RESOURCES)
        if sum(draw) != draw_count or any(
            need > stock for need, stock in zip(draw, state.bank_lower, strict=True)
        ):
            continue
        received = replace(
            state,
            hand=tuple(held + need for held, need in zip(state.hand, draw, strict=True)),
            bank_lower=tuple(stock - need for stock, need in zip(state.bank_lower, draw, strict=True)),
            bank_upper=tuple(stock - need for stock, need in zip(state.bank_upper, draw, strict=True)),
        )
        position = _Position(received, turn.holder)
        if (winning := _winning_paid_build(turn, position)) is not None:
            return action, winning
    return None


def _proof(
    turn: _PublicRace,
    proposed: Iterable[Action],
    bank_evidence: tuple[ResourceVector, ResourceVector] | None = None,
) -> TurnWinProof | None:
    route = tuple(proposed)
    if not route or any(
        action.kind not in _DETERMINISTIC
        or any(
            value is not None
            for value in (
                action.resource,
                action.second_resource,
                action.partner,
                action.offer_id,
            )
        )
        for action in route
    ):
        return None

    first = next((action for action in turn.view.legal_actions if action == route[0]), None)
    root = turn._project_root(first) if first is not None else None
    if root is None:
        return None
    position = _Position(root.state, root.holder)
    if bank_evidence is not None:
        lower, upper = bank_evidence
        initial = replace(turn.initial, bank_lower=lower, bank_upper=upper)
        position = _project(turn, _Position(initial, turn.holder), _as_step(first))
        if position is None:
            return None
    after_root = position
    checked = [first]
    for action in route[1:]:
        if turn.points(position.state, position.holder) >= turn.target:
            break
        position = _project(turn, position, _as_step(action))
        if position is None:
            return None
        checked.append(action)

    if turn.points(position.state, position.holder) < turn.target:
        return None
    return TurnWinProof(tuple(checked), after_root)


def prove_turn_route(view: Observation, actions: Iterable[Action]) -> TurnWinProof | None:
    """Independently verify a proposed build/trade route from this observation."""
    turn = _public_turn(view)
    return _proof(turn, actions) if turn is not None else None


def _can_finish(turn: _PublicRace, position: _Position) -> bool:
    """Compare known hand with optimistic joint costs of all possible point sources."""
    state = position.state
    points_needed = turn.target - turn.points(state, position.holder)
    available = sum(state.hand)
    road_count = sum(road.owner == turn.actor for road in state.roads)
    # A single road can join two existing paths. Count all existing pieces
    # toward the five-road minimum, even when they are actually disconnected.
    min_roads = max(0, 5 - road_count)
    for award in (False, True):
        if award and (position.holder == turn.actor or min_roads > state.roads_left):
            continue
        builds = max(0, points_needed - 2 * award)
        for cities in range(min(builds, state.cities_left) + 1):
            settlements = builds - cities
            if settlements > state.settlements_left + cities:
                continue
            cost = tuple(
                cities * c + settlements * s + award * min_roads * r
                for c, s, r in zip(_CITY_COST, _SETTLEMENT_COST, _ROAD_COST, strict=True)
            )
            # An exchange for a missing card spends at least two cards and
            # returns one, even if a later build opens a better harbor.
            missing = sum(max(0, c - h) for c, h in zip(cost, state.hand, strict=True))
            if sum(cost) + missing <= available:
                return True
    return False


def _candidates(turn: _PublicRace, state: ProjectedTurn):
    shape = turn._geometry(state.buildings, state.roads)
    for kind, stock, places in zip(
        _BUILD,
        (state.cities_left, state.settlements_left, state.roads_left),
        (shape.cities, shape.sites, shape.edges),
        strict=True,
    ):
        if stock:
            for target in places:
                step = PlannedStep(kind, target)
                if not _future_certainly_invalid(state, step):
                    yield step
    for donor, ratio in enumerate(turn._ratios(state.buildings)):
        if state.hand[donor] >= ratio:
            give = _vector(donor, ratio)
            for receiver, stock in enumerate(state.bank_lower):
                if receiver != donor and stock:
                    yield PlannedStep("MARITIME_TRADE", give=give, receive=_vector(receiver, 1))


def _search(turn: _PublicRace, max_nodes: int) -> TurnWinSearch:
    initial = _Position(turn.initial, turn.holder)
    if not _can_finish(turn, initial):
        return TurnWinSearch(None, "exhausted")
    frontier = deque()
    seen = {initial}
    nodes = 0

    for action in turn.view.legal_actions:
        if action.kind not in _DETERMINISTIC:
            continue
        if nodes >= max_nodes:
            return TurnWinSearch(None, "budget", nodes)
        nodes += 1
        root = turn._project_root(action)
        if root is None:
            continue
        position = _Position(root.state, root.holder)
        if position in seen:
            continue
        seen.add(position)
        frontier.append((position, (action,), position))

    while frontier:
        prior, route, after_root = frontier.popleft()
        if not _can_finish(turn, prior):
            continue
        for step in _candidates(turn, prior.state):
            if nodes >= max_nodes:
                return TurnWinSearch(None, "budget", nodes)
            nodes += 1
            position = _project(turn, prior, step)
            if position is None or position in seen:
                continue
            seen.add(position)
            if turn.points(position.state, position.holder) >= turn.target:
                proof = TurnWinProof((*route, _as_intention(step)), after_root)
                return TurnWinSearch(proof, "proved", nodes)
            frontier.append((position, (*route, _as_intention(step)), after_root))
    return TurnWinSearch(None, "exhausted", nodes)


def search_turn_win(view: Observation, *, max_nodes: int = _MAX_NODES) -> TurnWinSearch:
    """Return a shortest public proof found within a deterministic transition cap."""
    if type(max_nodes) is not int or max_nodes < 0:
        raise ValueError("max_nodes must be a nonnegative integer")
    turn = _public_turn(view)
    if turn is None:
        return TurnWinSearch(None, "unsupported")
    immediate = _immediate_win(turn)
    if immediate is not None:
        return TurnWinSearch(immediate, "immediate")
    return _search(turn, max_nodes)


@dataclass(frozen=True)
class _Continuation:
    view: Observation
    proof: TurnWinProof

    def revalidate(self, turn: _PublicRace) -> TurnWinProof | None:
        previous, current = self.view, turn.view
        expected = self.proof._after_root
        if (
            previous.player_id != current.player_id
            or previous.context.turn_number != current.context.turn_number
            or previous.context.version + 1 != current.context.version
            or previous.board != current.board
            or previous.development != current.development
            or previous.robber_tile != current.robber_tile
            or previous.context.has_played_development_card
            != current.context.has_played_development_card
            or previous.own_victory_points
            + expected.state.building_point_gain
            + 2
            * (
                int(expected.holder == current.player_id)
                - int(
                    next(
                        p for p in previous.players if p.player_id == current.player_id
                    ).has_longest_road
                )
            )
            != current.own_victory_points
            or expected.holder != turn.holder
            or any(
                first.resource_count != second.resource_count
                for first, second in zip(previous.players, current.players, strict=True)
                if first.player_id != current.player_id
            )
        ):
            return None

        state = turn.initial
        if (
            replace(
                expected.state,
                building_point_gain=0,
                bank_lower=state.bank_lower,
                bank_upper=state.bank_upper,
            )
            != state
        ):
            return None
        lower = tuple(map(max, state.bank_lower, expected.state.bank_lower))
        upper = tuple(map(min, state.bank_upper, expected.state.bank_upper))
        total = sum(current.rules.bank_resources) - sum(p.resource_count for p in current.players)
        if any(l > u for l, u in zip(lower, upper)) or not sum(lower) <= total <= sum(upper):
            return None
        return _proof(turn, self.proof.route[1:], (lower, upper))


class TurnWinPolicy:
    """Wrap a race policy with independent current-turn search and route carry."""

    def __init__(self, parent=None, *, search: bool = True, follow_through: bool = True):
        self.parent = RaceToTenPolicy() if parent is None else parent
        self.search = search
        self.follow_through = follow_through
        self._pending = None
        self._search_cache: tuple[Observation, TurnWinSearch] | None = None
        self.certified_action: Action | None = None

    def _search_result(self, view: Observation, turn: _PublicRace | None = None) -> TurnWinSearch:
        # Proof roots belong to the original legal menu, even when another
        # observation has identical contents. Only reuse this exact instance.
        previous = self._search_cache
        if previous is not None and previous[0] is view:
            return previous[1]
        result = search_turn_win(view) if turn is None else _search(turn, _MAX_NODES)
        self._search_cache = None if result.status == "unsupported" else (view, result)
        return result

    def has_winning_route(self, view: Observation) -> bool:
        """Check the static bounded search; carried routes are revalidated separately."""
        return self._search_result(view).proof is not None

    def pending_proof(self, view: Observation) -> TurnWinProof | None:
        """Revalidate a carried public route without advancing the action policy."""
        if self._pending is None:
            return None
        turn = _public_turn(view)
        return self._pending.revalidate(turn) if turn is not None else None

    def decide(self, view: Observation) -> TurnWinDecision:
        pending, self._pending = self._pending, None
        if self._search_cache is not None and self._search_cache[0] is not view:
            self._search_cache = None
        turn = _public_turn(view) if self.search or self.follow_through else None
        searched = TurnWinSearch(None, "not_searched")

        def use(proof: TurnWinProof, reason: str) -> TurnWinDecision:
            if self.follow_through and len(proof.route) > 1:
                self._pending = _Continuation(view, proof)
            return TurnWinDecision(
                proof.action, reason, proof.route, searched.status, searched.nodes
            )

        if turn is not None:
            immediate = _immediate_win(turn)
            if immediate is not None:
                return use(immediate, "immediate_win")
            if pending is not None:
                carried = pending.revalidate(turn)
                if carried is not None:
                    return use(carried, "carried_proof")
            if self.search:
                searched = self._search_result(view, turn)
                if searched.proof is not None:
                    return use(searched.proof, "search_proof")

        if (
            turn is not None
            and self.follow_through
            and callable(getattr(self.parent, "rank", None))
        ):
            ranked = self.parent.rank(view)
            action = ranked.action
            for root in ranked.roots:
                if root.action is action:
                    proof = _proof(turn, root.route)
                    if proof is not None and proof.action is action:
                        return use(proof, "parent_proof")
                    break
        else:
            action = self.parent.act(view)

        if not any(action is original for original in view.legal_actions):
            raise ValueError("parent must return an original legal action")
        return TurnWinDecision(
            action, "parent", search_status=searched.status, nodes=searched.nodes
        )

    def act(self, view: Observation) -> Action:
        decision = self.decide(view)
        self.certified_action = decision.action if decision.route else None
        return decision.action
