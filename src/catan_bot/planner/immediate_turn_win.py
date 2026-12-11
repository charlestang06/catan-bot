"""One-action wins certified from a corrected standard Catan public menu."""

from __future__ import annotations

from ..board import RulesConfig
from ..contracts import DEVELOPMENT_CARDS, Action, Observation
from .race_to_ten import _trail_length

_STANDARD = RulesConfig.standard()
_CANDIDATES = frozenset({"BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "PLAY_KNIGHT_CARD"})


def _settlement_leaves_own_road_longest(view, own, rivals, target: int) -> bool:
    if own.longest_road < 5:
        return False
    for rival in rivals:
        length = rival.longest_road
        if length >= own.longest_road:
            edges = tuple(
                view.board.edges[road.edge] for road in view.roads if road.owner == rival.player_id
            )
            if sum(target in edge for edge in edges) >= 2:
                blockers = frozenset(b.vertex for b in view.buildings if b.owner != rival.player_id)
                length = _trail_length(edges, blockers | {target})
            if length >= own.longest_road:
                return False
    return True


def _supported_turn(view: Observation) -> bool:
    context = view.context
    return not (
        context.kind not in ("TURN", "PLAY_TURN")
        or context.actor != context.turn_owner
        or context.actor != view.player_id
        or context.offer is not None
        or context.discard_remaining
        or view.schema_version != 1
        or view.board.version != "hex-v1"
        or view.rules != _STANDARD
        or len(view.players) != 4
        or {player.player_id for player in view.players} != set(range(4))
        or len(view.development) != len(DEVELOPMENT_CARDS)
        or sum(player.has_longest_road for player in view.players) > 1
        or sum(player.has_largest_army for player in view.players) > 1
    )


def _claims_largest_army(view, own, rivals):
    return (
        not own.has_largest_army
        and not view.context.has_played_development_card
        and view.development[0] > 0
        and own.played_knights + 1 >= max(3, *(p.played_knights + 1 for p in rivals))
    )


def immediate_win_action(view: Observation) -> Action | None:
    """Return an original menu action whose public point gain wins immediately."""
    if not _supported_turn(view):
        return None
    context = view.context
    missing = view.rules.victory_points - view.own_victory_points
    if not 1 <= missing <= 3:
        return None
    options = tuple(action for action in view.legal_actions if action.kind in _CANDIDATES)
    if not options:
        return None
    own = next(player for player in view.players if player.player_id == view.player_id)
    rivals = tuple(player for player in view.players if player.player_id != view.player_id)
    for action in options:
        if action.kind == "PLAY_KNIGHT_CARD":
            if missing <= 2 and _claims_largest_army(view, own, rivals):
                return action
        elif action.kind in ("BUILD_CITY", "BUILD_SETTLEMENT") and context.has_rolled:
            if missing == 1 or (
                action.kind == "BUILD_SETTLEMENT"
                and not own.has_longest_road
                and _settlement_leaves_own_road_longest(view, own, rivals, action.target)
            ):
                return action
        elif (
            action.kind == "BUILD_ROAD"
            and (context.has_rolled or context.free_roads)
            and missing <= 2
            and not own.has_longest_road
        ):
            threshold = max(5, *(rival.longest_road + 1 for rival in rivals))
            edges = tuple(
                view.board.edges[road.edge] for road in view.roads if road.owner == view.player_id
            )
            if len(edges) + 1 >= threshold:
                blockers = frozenset(b.vertex for b in view.buildings if b.owner != view.player_id)
                if _trail_length((*edges, view.board.edges[action.target]), blockers) >= threshold:
                    return action
    return None


def largest_army_build_finish(view: Observation) -> tuple[Action, Action] | None:
    """Find a one-point build followed by a Knight that clinches the game."""
    context = view.context
    if (
        not context.has_rolled or context.free_roads or not _supported_turn(view)
        or view.rules.victory_points - view.own_victory_points != 3
    ):
        return None
    knight = next((a for a in view.legal_actions if a.kind == "PLAY_KNIGHT_CARD"), None)
    build = next((a for a in view.legal_actions if a.kind in ("BUILD_CITY", "BUILD_SETTLEMENT")), None)
    if knight is None or build is None:
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != view.player_id)
    return (build, knight) if _claims_largest_army(view, own, rivals) else None
