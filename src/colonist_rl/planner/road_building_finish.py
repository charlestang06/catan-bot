"""Prove certain same-turn Road Building wins using public board geometry."""

from __future__ import annotations

from collections import deque
from dataclasses import replace

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import DEVELOPMENT_CARDS, Action, Observation, Road
from .public_turn_planner import PlannedStep, _PublicContract
from .race_to_ten import _as_intention, _PublicRace
from .turn_win_search import _Position, _project

_STANDARD = RulesConfig.standard()
_CARD = Action("PLAY_ROAD_BUILDING")
_CARD_INDEX = DEVELOPMENT_CARDS.index("ROAD_BUILDING")


def _eligible(view: Observation) -> bool:
    c = view.context
    if len(view.development) != len(DEVELOPMENT_CARDS):
        return False
    if not c.free_roads and (c.has_played_development_card or view.development[_CARD_INDEX] < 1):
        return False
    return (
        c.kind in ("TURN", "PLAY_TURN")
        and c.actor == c.turn_owner == view.player_id
        and view.player_id in range(4)
        and c.offer is None
        and c.discard_remaining == 0
        and c.free_roads in (0, 1, 2)
        and view.schema_version == 1
        and view.board.version == "hex-v1"
        and view.rules == _STANDARD
        and len(view.players) == 4
        and {p.player_id for p in view.players} == set(range(4))
        and 1 <= view.rules.victory_points - view.own_victory_points <= 3
        and sum(p.has_longest_road for p in view.players) <= 1
    )


def _paid_build(turn: _PublicRace, prior: _Position) -> Action | None:
    """Exactly one funded and stock-backed build after the free effect resolves."""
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


def find_road_building_finish(view: Observation) -> tuple[Action, ...] | None:
    """Return a guaranteed winning route rooted in the current legal menu.

    Before rolling, the award must win by itself. After rolling, the final
    point may come from one build paid for by the hand already held.
    """
    if not _eligible(view):
        return None
    context = view.context
    menu = {a: a for a in view.legal_actions}
    if context.free_roads:
        if not context.has_played_development_card or any(a.kind != "BUILD_ROAD" for a in menu):
            return None
        prefix, remaining = (), context.free_roads
    else:
        if _CARD not in menu:
            return None
        prefix, remaining = (menu[_CARD],), 2
    own = next(p for p in view.players if p.player_id == view.player_id)
    missing = view.rules.victory_points - view.own_victory_points
    if own.roads_left <= 0:
        return None
    # Free roads preserve the hand. A route needing a building point must be
    # able to pay for a settlement or city with the current cards and stock.
    building_points_needed = missing - 2 * (not own.has_longest_road)
    if building_points_needed > int(context.has_rolled):
        return None
    if building_points_needed == 1 and not any(
        stock > 0 and all(h >= c for h, c in zip(view.hand, PUBLIC_BUILD_COSTS[kind], strict=True))
        for stock, kind in (
            (own.settlements_left, "BUILD_SETTLEMENT"),
            (own.cities_left, "BUILD_CITY"),
        )
    ):
        return None
    try:
        turn = _PublicRace(view)
    except _PublicContract:
        return None
    initial = _Position(turn.initial, turn.holder)
    queue = deque([(initial, remaining, prefix)])
    seen = {(initial, remaining)}
    # A free placement may win immediately, ending the game inside the effect.
    while queue:
        prior, left, route = queue.popleft()
        state = prior.state
        shape = turn._geometry(state.buildings, state.roads)
        if left > 0 and state.roads_left > 0 and shape.edges:
            for edge in shape.edges:
                action = Action("BUILD_ROAD", target=edge)
                if not route:
                    action = menu.get(action)
                    if action is None:
                        continue
                roads = tuple(sorted((*state.roads, Road(edge, turn.actor)), key=lambda r: r.edge))
                after = replace(state, roads=roads, roads_left=state.roads_left - 1)
                pos = _Position(after, turn._award_after(after, prior.holder, action.kind))
                path = (*route, action)
                if turn.points(after, pos.holder) >= turn.target:
                    return path
                if (pos, left - 1) not in seen:
                    seen.add((pos, left - 1))
                    queue.append((pos, left - 1, path))
        elif prior != initial and context.has_rolled:
            paid = _paid_build(turn, prior)
            if paid is not None:
                return (*route, paid)
    return None
