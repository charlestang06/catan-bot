"""Carry a public expansion plan from its first connecting road to its exact settlement."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ..board import RulesConfig
from ..contracts import Action, Observation, PublicPlayer, Road
from ..settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)
from .destination_roads import _routes
from .opening_portfolios import _longest_trail
from .public_turn_planner import _context_supported, _PublicContract
from .race_to_ten import _PublicRace
from .road_continuation import _distances
from .road_plan_value import SitePrice, price_expansion_sites

_STANDARD = RulesConfig.standard()
_MAX_ROADS = 3


@dataclass(frozen=True)
class DestinationDecision:
    ordinary: Action
    selected: Action
    previous_target: int | None
    target: int | None
    route: tuple[int, ...]
    source: str | None
    reason: str


def award_road_length(view: Observation, actor: PublicPlayer, edge: int) -> int:
    """Length after this road if it wins the award or stretches a threatened lead."""
    enemies = [p.longest_road for p in view.players if p.player_id != actor.player_id]
    rival = max(enemies, default=0)
    if actor.has_longest_road:
        if rival + 1 < actor.longest_road:
            return 0
        needed = actor.longest_road + 1
    else:
        needed = max(5, rival + 1)
    edges = tuple(view.board.edges[r.edge] for r in view.roads if r.owner == actor.player_id)
    if len(edges) + 1 < needed:
        return 0
    blockers = frozenset(b.vertex for b in view.buildings if b.owner != actor.player_id)
    length = _longest_trail((*edges, view.board.edges[edge]), blockers)
    return length if length >= needed else 0


def _preserves_road_award(view: Observation, actor: PublicPlayer, edge: int) -> bool:
    return bool(award_road_length(view, actor, edge))


def _dead_end(view: Observation, edge: int, stock: int) -> bool:
    """A paid edge may serve an unmodeled award, denial or longer expansion. Preserve each."""
    board, roads, buildings, seat = view.board, view.roads, view.buildings, view.player_id
    after_roads = (*roads, Road(edge, seat))
    old_edges = set(connectable_road_edges(board, buildings, roads, seat))
    if set(connectable_road_edges(board, buildings, after_roads, seat)) - old_edges:
        return False
    if any(
        edge in connectable_road_edges(board, buildings, roads, p.player_id)
        for p in view.players
        if p.player_id != seat and p.roads_left
    ):
        return False
    own = tuple(board.edges[r.edge] for r in roads if r.owner == seat)
    blockers = frozenset(b.vertex for b in buildings if b.owner != seat)
    if _longest_trail((*own, board.edges[edge]), blockers) > _longest_trail(own, blockers):
        return False
    before = _distances(view, roads, stock)
    after = _distances(view, after_roads, stock - 1)
    excluded = settlement_exclusion(board, buildings)
    return not any(
        steps < before.get(v, stock + 1) for v, steps in after.items() if v not in excluded
    )


def _cuts_rival_road(view: Observation, vertex: int) -> bool:
    claims = Counter(
        road.owner
        for road in view.roads
        if road.owner != view.player_id and vertex in view.board.edges[road.edge]
    )
    return any(count >= 2 for count in claims.values())


def _loses_same_turn_points(view: Observation, ordinary: Action, proposed: Action) -> bool:
    """Test changed settlement sites against scoring purchases that are payable now."""
    # A settlement uses four cards. A road to take an award is the cheapest
    # possible follow-on purchase. An immediate settlement cut is guarded separately.
    if sum(view.hand) < 6:
        return False
    try:
        race = _PublicRace(view)
    except _PublicContract:
        return False
    original = race._project_root(ordinary)
    if original is None:
        return False
    state, holder, _ = race._turn(original.state, original.holder, frozenset())
    points = race.points(state, holder)
    if points <= view.own_victory_points + 1:
        return False
    other = race._project_root(proposed)
    if other is None:
        return True
    state, holder, _ = race._turn(other.state, other.holder, frozenset())
    return race.points(state, holder) < points


def _road_options(view, ordinary, previous_route, stock):
    """One shortest executable route per destination, keeping the incumbent road on equal paths."""
    legal = {a.target: a for a in view.legal_actions if a.kind == "BUILD_ROAD"}
    routes = {}
    for site, paths in _routes(view, min(_MAX_ROADS, stock)).items():
        # An already connected site needs no road. A detour to it is not an expansion.
        if not paths[0]:
            continue
        options = (path for path in paths if path[0] in legal)
        route = min(
            options,
            default=(),
            key=lambda path: (len(path), path != previous_route, path[0] != ordinary.target, path),
        )
        if route:
            routes[site] = route
    prices: dict[int, SitePrice] = {}
    for distance in sorted({len(path) for path in routes.values()}):
        sites = [site for site, path in routes.items() if len(path) == distance]
        prices.update(
            price_expansion_sites(
                view, sites, roads_to_pay=max(0, distance - view.context.free_roads)
            )
        )
    return legal, routes, prices


class DestinationFollowThrough:
    """One seat's current destination. Validate it against the public board at every decision."""

    def __init__(self):
        self.target: int | None = None
        self.route: tuple[int, ...] = ()
        self.source: str | None = None
        self.last_decision: DestinationDecision | None = None
        self._last_view: Observation | None = None
        self._alternate: tuple[int, tuple[int, ...]] | None = None

    def remember(
        self,
        target: int,
        route: tuple[int, ...],
        *,
        alternate: tuple[int, tuple[int, ...]] | None = None,
    ) -> None:
        self.target, self.route, self.source = target, tuple(route), "opening"
        self._alternate = alternate
        self.last_decision = None
        self._last_view = None

    def _clear(self) -> None:
        self.target, self.route, self.source = None, (), None
        self._alternate = None

    def _switch_to_alternate(self, view, excluded):
        alternate, self._alternate = self._alternate, None
        if alternate is None:
            return False
        site, route = alternate
        owned = {r.edge for r in view.roads if r.owner == view.player_id}
        if site in excluded or any(
            r.edge in route and r.owner != view.player_id for r in view.roads
        ):
            return False
        self.target, self.route, self.source = (
            site,
            tuple(e for e in route if e not in owned),
            "opening_alternate",
        )
        return True

    def _record(self, ordinary, selected, previous, reason):
        self.last_decision = DestinationDecision(
            ordinary, selected, previous, self.target, self.route, self.source, reason
        )
        return selected

    def _settle(self, view, ordinary, previous, legal):
        prices = price_expansion_sites(view, legal, roads_to_pay=0)
        # A direct site can be claimed now from the original legal menu. Ties keep a
        # retained plan, then the ordinary site's value, then a deterministic site ID.
        best = max(
            legal,
            key=lambda v: (
                prices[v].score,
                v == self.target,
                v == ordinary.target and ordinary.kind == "BUILD_SETTLEMENT",
                -v,
            ),
        )
        reason = "settle_destination"
        if (
            ordinary.kind == "BUILD_SETTLEMENT"
            and best != ordinary.target
            and _loses_same_turn_points(view, ordinary, legal[best])
        ):
            best = ordinary.target
            reason = "preserve_same_turn_points"
        if best != self.target:
            self.source, self._alternate = "expansion", None
        self.target, self.route = best, ()
        return self._record(ordinary, legal[best], previous, reason)

    def _road(self, view, ordinary, previous, stock):
        legal, routes, prices = _road_options(view, ordinary, self.route, stock)
        candidates = [
            v for v, price in prices.items() if price.score > 0 and not price.rival_can_preempt
        ]
        # The tested opening intervention compared the remembered connector to the actual
        # competing road's newly exposed sites. Keep that comparison when it still applies.
        chosen = None
        if (
            self.source in ("opening", "opening_alternate")
            and self.target in candidates
            and len(routes[self.target]) == 1
        ):
            competing = [v for v, path in routes.items() if path == (ordinary.target,)]
            actual = routes[self.target][0] == ordinary.target
            if actual or all(prices[self.target].score > prices[v].score for v in competing):
                chosen = self.target
        if chosen is None and candidates:
            chosen = max(
                candidates,
                key=lambda v: (
                    prices[v].score,
                    v == self.target,
                    routes[v][0] == ordinary.target,
                    -len(routes[v]),
                    -v,
                ),
            )
        if self.target is not None and self.target in connected_settlement_sites(
            view.board, view.buildings, view.roads, view.player_id
        ):
            # We already paid to connect the target. Compare its remaining cost against a
            # new expedition. If an extra paid road delays it, reserve its wood and brick.
            connected = price_expansion_sites(view, (self.target,), roads_to_pay=0)[self.target]
            if not connected.rival_can_preempt and (
                chosen is None or connected.score >= prices[chosen].score
            ):
                self.route = ()
                end = next((a for a in view.legal_actions if a.kind == "END_TURN"), None)
                if (
                    not view.context.free_roads
                    and end is not None
                    and not connected.settles_now
                    and sum(view.hand) <= view.rules.robber_discard_threshold
                ):
                    spent = price_expansion_sites(view, (self.target,), roads_to_pay=1)[self.target]
                    if spent.score < connected.score:
                        return self._record(ordinary, end, previous, "reserve_connected_settlement")
                return self._record(ordinary, ordinary, previous, "retain_connected_destination")
        if chosen is None:
            if self.route:
                self._clear()
            end = next((a for a in view.legal_actions if a.kind == "END_TURN"), None)
            if (
                end is not None
                and not view.context.free_roads
                and _dead_end(view, ordinary.target, stock)
            ):
                settlements = {
                    a.target: a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"
                }
                if settlements:
                    return self._settle(view, ordinary, previous, settlements)
                return self._record(ordinary, end, previous, "decline_dead_end_road")
            return self._record(ordinary, ordinary, previous, "no_fundable_safe_route")
        if chosen != self.target:
            self.source, self._alternate = "expansion", None
        self.target, self.route = chosen, routes[chosen]
        return self._record(ordinary, legal[self.route[0]], previous, "road_to_destination")

    def choose(self, view: Observation, ordinary: Action) -> Action:
        last = self.last_decision
        if self._last_view is view and last is not None and last.ordinary is ordinary:
            return last.selected
        self._last_view, self.last_decision = view, None
        previous = self.target
        lifecycle = None
        if self.target is not None:
            if any(b.vertex == self.target and b.owner == view.player_id for b in view.buildings):
                self._clear()
                lifecycle = "destination_acquired"
            elif self.target in (excluded := settlement_exclusion(view.board, view.buildings)):
                if self._switch_to_alternate(view, excluded):
                    lifecycle = "alternate_after_block"
                else:
                    self._clear()
                    lifecycle = "destination_blocked"
            elif self.route:
                owns = {r.edge for r in view.roads if r.owner == view.player_id}
                while self.route and self.route[0] in owns:
                    self.route = self.route[1:]
                if any(r.edge in self.route and r.owner != view.player_id for r in view.roads):
                    self.route = ()
                    lifecycle = (
                        "alternate_after_block"
                        if self._switch_to_alternate(view, excluded)
                        else "route_blocked"
                    )
        if lifecycle:
            self._record(ordinary, ordinary, previous, lifecycle)
        context = view.context
        free_road = (
            ordinary.kind == "BUILD_ROAD"
            and context.free_roads > 0
            and context.actor == context.turn_owner == view.player_id
            and view.schema_version == 1
            and view.board.version == "hex-v1"
            and all(a.kind == "BUILD_ROAD" for a in view.legal_actions)
        )
        if view.rules != _STANDARD or not (_context_supported(view) or free_road):
            return ordinary
        if ordinary.kind not in {"BUILD_ROAD", "BUILD_SETTLEMENT", "END_TURN"}:
            return ordinary
        if ordinary.kind == "END_TURN" and self.target is None:
            return ordinary
        actor = next(p for p in view.players if p.player_id == view.player_id)
        settlements = {a.target: a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"}
        if not actor.settlements_left:
            return ordinary
        near_finish = view.own_victory_points >= view.rules.victory_points - 3 or any(
            p.victory_points >= view.rules.victory_points - 1 for p in view.players
        )
        if near_finish and not (
            ordinary.kind == "BUILD_SETTLEMENT"
            and self.target in settlements
            and view.own_victory_points + 1 < view.rules.victory_points
        ):
            return ordinary
        if ordinary.kind == "BUILD_ROAD" and _preserves_road_award(view, actor, ordinary.target):
            return self._record(ordinary, ordinary, previous, "preserve_road_award")
        if ordinary.kind == "BUILD_SETTLEMENT" and _cuts_rival_road(view, ordinary.target):
            return self._record(ordinary, ordinary, previous, "preserve_settlement_cut")
        if ordinary.kind == "BUILD_SETTLEMENT" or self.target in settlements:
            return self._settle(view, ordinary, previous, settlements)
        if ordinary.kind == "BUILD_ROAD" and actor.roads_left:
            return self._road(view, ordinary, previous, actor.roads_left)
        return ordinary
