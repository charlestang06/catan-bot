"""One-round Largest Army protection for the current award holder."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from ..board import RulesConfig
from ..contracts import Action, Observation
from ..race_ssl import _geometry_recipes
from .immediate_turn_win import immediate_win_action

KNIGHT = "PLAY_KNIGHT_CARD"


@dataclass(frozen=True)
class ArmyThreat:
    seat: int
    played: int
    unplayed: int
    visible_vp: int
    could_win: bool


@dataclass(frozen=True)
class ArmyDefenseChoice:
    action: Action
    reason: str
    threats: tuple[ArmyThreat, ...]


def army_threats(view: Observation) -> tuple[ArmyThreat, ...] | None:
    """Return upper-bound challengers before the current holder can act again."""
    context = view.context
    if (
        view.rules != RulesConfig.standard()
        or context.kind not in ("TURN", "PLAY_TURN")
        or context.actor != context.turn_owner
        or context.actor != view.player_id
        or context.free_roads
    ):
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = [p for p in view.players if p.player_id != view.player_id]
    if (
        not own.has_largest_army
        or own.played_knights < 3
        or any(p.has_largest_army or p.played_knights > own.played_knights for p in rivals)
    ):
        return None

    # Other players get one normal turn each. Playing once can beat the
    # incumbent only from a tie, and a development card purchased on that
    # turn cannot be played during it.
    return tuple(
        ArmyThreat(
            p.player_id,
            p.played_knights,
            p.development_count,
            p.victory_points,
            p.victory_points + 2 >= view.rules.victory_points,
        )
        for p in rivals
        if p.played_knights == own.played_knights and p.development_count > 0
    )


def _robber_release(view):
    tile = next(t for t in view.board.tiles if t.id == view.robber_tile)
    return bool(
        tile.number
        and any(
            b.owner == view.player_id and b.vertex in view.board.tile_vertices[tile.id]
            for b in view.buildings
        )
    )


def _scoring_steal(view):
    needed = set()
    for recipe in _geometry_recipes(view, view.player_id):
        deficits = tuple(max(0, c - h) for c, h in zip(recipe, view.hand, strict=True))
        if sum(deficits) == 1:
            needed.add(deficits.index(1))
    if not needed:
        return False
    open_vertices = {
        v
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True)
        if tile.id != view.robber_tile
        for v in vertices
    }
    targets = {b.owner for b in view.buildings if b.vertex in open_vertices} - {view.player_id}
    beliefs = {b.player_id: b for b in view.beliefs}
    close = view.own_victory_points + 1 >= view.rules.victory_points
    for player in view.players:
        if player.player_id not in targets or not player.resource_count:
            continue
        holding = beliefs.get(player.player_id)
        if holding is None:
            if close:
                return True
            continue
        evidence = holding.upper if close else holding.lower
        if any(evidence[i] > 0 for i in needed):
            return True
    return False


def choose_army_defense(
    view: Observation, baseline: Action, ordinary: Callable[[Observation], Action]
) -> ArmyDefenseChoice | None:
    """Return an exact override, leaving ordinary purchases to the parent."""
    threats = army_threats(view)
    if threats is None or not any(a is baseline for a in view.legal_actions):
        return None
    knight = next((a for a in view.legal_actions if a.kind == KNIGHT), None)
    if knight is None or immediate_win_action(view) is not None:
        return None
    if threats:
        if baseline is knight:
            return None
        if any(t.could_win for t in threats):
            return ArmyDefenseChoice(knight, "block_possible_win", threats)
        if baseline.kind == "END_TURN" or baseline.kind.startswith("PLAY_"):
            return ArmyDefenseChoice(knight, "defend_before_close", threats)
        return None
    if baseline is not knight or _robber_release(view) or _scoring_steal(view):
        return None
    remaining = tuple(a for a in view.legal_actions if a is not knight)
    if not remaining:
        return None
    alternative = ordinary(replace(view, legal_actions=remaining))
    if not any(a is alternative for a in remaining):
        raise ValueError("ordinary policy must select an original remaining action")
    return ArmyDefenseChoice(alternative, "save_safe_knight", threats)
