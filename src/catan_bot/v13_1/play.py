"""Conservative, decision-local checks on V13's regular post-roll menu."""

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation
from ..planner.immediate_turn_win import immediate_win_action
from ..planner.opening_portfolios import _owned_pips
from ..settlement_sites import (
    connectable_road_edges,
    settlement_exclusion,
    settlement_site_distances,
)
from ..strategy_controller import _port_gains, _vertex_pips

_POINTS = {"BUILD_CITY", "BUILD_SETTLEMENT"}
_DEV = "BUY_DEVELOPMENT_CARD"
_ROAD_AND_SITE = tuple(
    a + b for a, b in zip(
        PUBLIC_BUILD_COSTS["BUILD_ROAD"], PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], strict=True
    )
)


def _ordinary(view):
    ctx = view.context
    return (
        ctx.kind in ("TURN", "PLAY_TURN") and ctx.actor == ctx.turn_owner == view.player_id
        and ctx.has_rolled and not ctx.free_roads and not ctx.discard_remaining and ctx.offer is None
    )


def _values(view):
    """Pips, with extra credit for scarce grain/ore and useful new ports."""
    pips = _vertex_pips(view, suppress_robber=False)
    owned = _owned_pips(view, pips, view.player_id)
    ports = _port_gains(view, list(owned))
    return [
        sum(row) + sum(row[i] for i in (3, 4) if owned[i] < 5) / 2 + ports.get(v, 0)
        for v, row in enumerate(pips)
    ]


def _contested(view, excluded):
    threatened = set()
    for player in view.players:
        if player.player_id == view.player_id:
            continue
        for vertex, distance in settlement_site_distances(view, player.player_id, excluded).items():
            if player.resource_count >= 4 + 2 * distance:
                threatened.add(vertex)
    # A rival can close the site by settling one vertex away as well.
    return threatened | {
        v for edge in view.board.edges if threatened.intersection(edge) for v in edge
    }


def urgent_settlement(view: Observation) -> Action | None:
    """Finish a funded race before another invitation can consume its payment."""
    if not _ordinary(view) or any(a.kind == "BUILD_CITY" for a in view.legal_actions):
        return None
    options = [a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"]
    if not options:
        return None
    excluded = settlement_exclusion(view.board, view.buildings)
    contested = _contested(view, excluded)
    values = _values(view)
    # After claiming the only approach, the shared edge is no longer open.
    # Finish at the shared tip even if the rival still has only road money.
    if len(options) == 1:
        site = options[0].target
        if values[site] >= 7 and any(
            p.player_id != view.player_id and p.resource_count >= 2
            and settlement_site_distances(view, p.player_id, excluded).get(site) == 0
            for p in view.players
        ):
            return options[0]
    return max(
        (a for a in options if a.target in contested and values[a.target] >= 5),
        key=lambda a: values[a.target], default=None,
    )


def urgent_road(view: Observation) -> Action | None:
    """Claim a contested approach only if we can settle it this turn."""
    if not _ordinary(view) or any(a.kind in _POINTS for a in view.legal_actions):
        return None
    return _race(view, allow_shortage=False)


def _race(view, *, allow_shortage):
    missing = sum(max(c - h, 0) for h, c in zip(view.hand, _ROAD_AND_SITE, strict=True))
    if missing > int(allow_shortage):
        return None
    roads = [a for a in view.legal_actions if a.kind == "BUILD_ROAD"]
    if not roads or immediate_win_action(view) is not None:
        return None
    excluded = settlement_exclusion(view.board, view.buildings)
    own = settlement_site_distances(view, view.player_id, excluded)
    contested = _contested(view, excluded)
    values = _values(view)
    options = [
        (values[v], action) for action in roads for v in view.board.edges[action.target]
        if own.get(v) == 1 and v in contested and values[v] >= 5
    ]
    if options and not missing:
        return max(options, key=lambda pair: pair[0])[1]

    # A rival may only need lumber and brick to cut our last approach.
    # Reserve at most one missing card for the follow-up. Do not consume
    # another road once the site is connected, or chase a weak destination.
    if len(own) != 1:
        return None
    site, distance = next(iter(own.items()))
    approaches = [a for a in roads if site in view.board.edges[a.target]]
    if distance != 1 or len(approaches) != 1 or values[site] < 7:
        return None
    road = approaches[0]
    for rival in view.players:
        if rival.player_id == view.player_id or not rival.roads_left or rival.resource_count < 2:
            continue
        if road.target in connectable_road_edges(
            view.board, view.buildings, view.roads, rival.player_id
        ):
            return road
    return None


def _dead_end(view, road):
    """An isolated blocked spur cannot reach a site or connect two branches."""
    edges = view.board.edges
    network = {b.vertex for b in view.buildings if b.owner == view.player_id}
    network.update(v for r in view.roads if r.owner == view.player_id for v in edges[r.edge])
    tips = set(edges[road.target]) - network
    if len(tips) != 1:
        return False
    tip = tips.pop()
    if any(b.vertex == tip for b in view.buildings):
        return True
    occupied = {r.edge for r in view.roads} | {road.target}
    return tip in settlement_exclusion(view.board, view.buildings) and not any(
        tip in edge and i not in occupied for i, edge in enumerate(edges)
    )


def choose_play(view: Observation, native: Action) -> Action:
    """Recompute from the current menu after every action, including rival blocks."""
    if not _ordinary(view) or native not in view.legal_actions:
        return native
    win = immediate_win_action(view)
    if win is not None:
        return win
    if native.kind not in ("END_TURN", "BUILD_ROAD", _DEV, "MARITIME_TRADE"):
        return native
    if native.kind == "BUILD_ROAD" and (claim := urgent_settlement(view)):
        return claim
    if native.kind == "BUILD_ROAD":
        # Preserve possible road award lines and purposeful connecting roads.
        own = next(p for p in view.players if p.player_id == view.player_id)
        if own.longest_road >= 4 or own.has_longest_road or not _dead_end(view, native):
            return native
    points = [a for a in view.legal_actions if a.kind in _POINTS]
    if not points:
        # Let trades fill the last missing card before reserving the only
        # approach. A maritime conversion may itself fund the next build.
        road = _race(view, allow_shortage=native.kind in ("END_TURN", "BUILD_ROAD"))
        if road is not None:
            return road
        if native.kind == "BUILD_ROAD" or (
            native.kind == "END_TURN" and sum(view.hand) > view.rules.robber_discard_threshold
        ):
            return next((a for a in view.legal_actions if a.kind == _DEV), native)
        return native

    values = _values(view)
    threatened = _contested(view, settlement_exclusion(view.board, view.buildings))

    def score(action):
        contest = action.kind == "BUILD_SETTLEMENT" and action.target in threatened
        return values[action.target] + 3 * contest

    best = max(points, key=score)
    if native.kind in ("END_TURN", "BUILD_ROAD"):
        return best
    # Keep flexible sequencing when both purchases fit. Preserve a bank
    # exchange that completes a city or still leaves the direct build intact.
    payment = PUBLIC_BUILD_COSTS.get(native.kind, native.give)
    after = tuple(h - g + r for h, g, r in zip(view.hand, payment, native.receive, strict=True))

    def funded(kind):
        return all(h >= c for h, c in zip(after, PUBLIC_BUILD_COSTS[kind], strict=True))

    if funded(best.kind) or (native.kind == "MARITIME_TRADE" and funded("BUILD_CITY")):
        return native
    if view.own_victory_points >= view.rules.victory_points - 2 or score(best) >= 5:
        return best
    return native
