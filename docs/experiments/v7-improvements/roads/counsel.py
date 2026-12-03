"""Frozen competing-purchase rule, applied once per held-out game."""

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner.destination_followthrough import _preserves_road_award
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.settlement_sites import connectable_road_edges


def alternative(view, actor, road):
    seat = view.player_id
    own = next(p for p in view.players if p.player_id == seat)
    rivals = [p for p in view.players if p.player_id != seat]
    if (
        view.own_victory_points >= 7
        or max(p.victory_points for p in rivals) >= 9
        or actor._finisher.certified_action is road
        or actor._economy.committed_action is road
        or _preserves_road_award(view, own, road.target)
    ):
        return None
    if any(
        p.roads_left
        and road.target
        in connectable_road_edges(view.board, view.buildings, view.roads, p.player_id)
        for p in rivals
    ):
        return None
    board = board_production(view.board)
    for kind in ("BUILD_CITY", "BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"):
        actions = [a for a in view.legal_actions if a.kind == kind]
        if kind == "BUILD_SETTLEMENT":
            actions = [a for a in actions if a.target != actor.destination_plan.target]
        if actions:
            if kind == "BUY_DEVELOPMENT_CARD":
                return actions[0]
            return max(actions, key=lambda a: (board.pips[a.target].sum(), -a.target))
    missing = sum(
        max(0, need - have)
        for need, have in zip(PUBLIC_BUILD_COSTS["BUILD_CITY"], view.hand, strict=True)
    )
    if (
        own.cities_left
        and missing == 1
        and any(b.owner == seat and b.level == 1 for b in view.buildings)
    ):
        return next((a for a in view.legal_actions if a.kind == "END_TURN"), None)
    return None
