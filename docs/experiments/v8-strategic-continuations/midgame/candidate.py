"""Compare two-point routes from the focal player's actual public menu."""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import Building, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.planner.road_plan_value import (
    ROAD_COST,
    SETTLEMENT_COST,
    board_production,
    city_times,
    first_affordable,
    maritime_ratios,
    settlement_payment,
)
from colonist_rl.planner.settlement_arrival import _income
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

CITY, SETTLE, ROAD, KNIGHT = "BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "PLAY_KNIGHT_CARD"
CITY_COST = np.array(PUBLIC_BUILD_COSTS[CITY])
TYPES = {CITY, SETTLE, ROAD, KNIGHT}


@dataclass(frozen=True)
class Route:
    category: str
    steps: tuple
    score: float
    pips: int


def geometry(view):
    own = next(p for p in view.players if p.player_id == view.player_id)
    rival = [p for p in view.players if p.player_id != own.player_id]
    return own, rival


def wins_road(view, extra, rivals):
    edges = tuple(sorted([r.edge for r in view.roads if r.owner == view.player_id] + list(extra)))
    blocked = tuple(sorted(b.vertex for b in view.buildings if b.owner != view.player_id))
    required = max(5, 1 + max(p.longest_road for p in rivals))
    return len(edges) >= required and _trail(view.board, edges, blocked) >= required


def economic(view):
    board = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == view.player_id]
    ratios = maritime_ratios(board.ports, (b.vertex for b in homes))
    income = _income(view, board, homes)
    return board, homes, ratios, income


def routes(view):
    own, rivals = geometry(view)
    menu = {(a.kind, a.target) for a in view.legal_actions}
    board, homes, ratios, income = economic(view)
    sites = [b.vertex for b in homes if b.level == 1]
    add = lambda vertex: _income(view, board, [Building(vertex, own.player_id)])
    pips = lambda vertex: int(board.pips[vertex].sum())
    hand = np.asarray(view.hand)
    out = []
    if own.cities_left >= 2 and len(sites) >= 2:
        for site in sites:
            first = (CITY, site)
            if first in menu:
                next_site = max((s for s in sites if s != site), key=lambda s: (pips(s), -s))
                t = first_affordable(hand - CITY_COST + income + add(site), CITY_COST, ratios)
                out.append(
                    Route(
                        "cities",
                        (first, (CITY, next_site)),
                        float(t.mean()),
                        pips(site) + pips(next_site),
                    )
                )
    roads = sorted(t for k, t in menu if k == ROAD)
    if own.settlements_left and own.cities_left:
        unavailable = settlement_exclusion(view.board, view.buildings)
        connected = set(
            connected_settlement_sites(view.board, view.buildings, view.roads, own.player_id)
        )
        threatened = set()
        for p in rivals:
            if p.settlements_left and p.resource_count >= 4:
                for s in connected_settlement_sites(
                    view.board, view.buildings, view.roads, p.player_id
                ):
                    threatened.update([s, *board.edges_by_neighbor[s]])
        for access in (False, True):
            paths = (
                [
                    (e, s)
                    for e in roads
                    for s in view.board.edges[e]
                    if s not in unavailable | connected
                ]
                if access
                else [(None, s) for s in connected if (SETTLE, s) in menu]
            )
            if not paths:
                continue
            holdings = hand + income - (ROAD_COST if access else 0)
            first, paid = settlement_payment(holdings, SETTLEMENT_COST, ratios)
            estimates = {}
            for edge, site in paths:
                if access and site in threatened and first[0] != 0:
                    continue
                if site not in estimates:
                    after_ratios = maritime_ratios(board.ports, (*[b.vertex for b in homes], site))
                    second = city_times(holdings, add(site), first, paid, after_ratios)
                    estimates[site] = float(second.mean() + 0.25 * first.mean())
                steps = (((ROAD, edge),) if access else ()) + ((SETTLE, site), (CITY, site))
                out.append(Route("settle_city", steps, estimates[site], pips(site)))
    if (
        (KNIGHT, None) in menu
        and not own.has_largest_army
        and own.played_knights + 1 >= max(3, 1 + max(p.played_knights for p in rivals))
    ):
        out.append(Route("army", ((KNIGHT, None),), 0.75, 0))
    if roads and not own.has_longest_road:
        t = float(first_affordable(hand - ROAD_COST + income, ROAD_COST, ratios).mean())
        for edge in roads:
            if wins_road(view, (edge,), rivals):
                out.append(Route("road_award", ((ROAD, edge),), 0.75, 0))
            elif own.roads_left >= 2 and sum(
                r.owner == own.player_id for r in view.roads
            ) + 2 >= max(5, 1 + max(p.longest_road for p in rivals)):
                extended = (*view.roads, Road(edge, own.player_id))
                for second in connectable_road_edges(
                    view.board, view.buildings, extended, own.player_id
                ):
                    if wins_road(view, (edge, second), rivals):
                        out.append(
                            Route("road_award", ((ROAD, edge), (ROAD, second)), 1.25 * t + 0.75, 0)
                        )
    return out


class Midgame(PlannerPolicy):
    def __init__(self, follow):
        super().__init__()
        self.follow = follow
        self.stats = Counter()
        self.decisions = []
        self.root = None
        self.pending = ()

    def act(self, view):
        stock = super().act(view)
        ctx = view.context
        if (
            ctx.kind != "PLAY_TURN"
            or ctx.turn_owner != view.player_id
            or not ctx.has_rolled
            or ctx.free_roads
            or ctx.offer
        ):
            return stock
        if self._finisher.certified_action is stock or immediate_win_action(view) is stock:
            return stock
        own, rivals = geometry(view)
        peak = max(p.victory_points for p in rivals)
        if self.root is not None:
            if self.follow and self.pending:
                return self.continue_route(view, stock, own, rivals, peak)
            return stock
        if stock.kind not in TYPES or not 4 <= view.own_victory_points <= 6 or peak > 8:
            return stock
        key = (stock.kind, stock.target)
        options = routes(view)
        baseline = [p for p in options if p.steps[0] == key]
        if len({p.category for p in options}) < 2 or not baseline:
            return stock
        self.stats["opportunities"] += 1
        rank = lambda p: (p.score, p.steps[0] != key, -p.pips, p.steps)
        best = min(options, key=rank)
        prior = min(baseline, key=rank)
        if prior.score - best.score < 0.75:
            return stock
        self.root = {
            "turn": ctx.turn_number,
            "version": ctx.version,
            "own": view.own_victory_points,
            "peak": peak,
            "hand": list(view.hand),
            "stock": key,
            "selected": best.steps[0],
            "route": best.category,
            "stock_route": prior.category,
            "before": prior.score,
            "after": best.score,
            "steps": best.steps,
            "family_prices": {
                f: min(p.score for p in options if p.category == f)
                for f in sorted({p.category for p in options})
            },
        }
        self.stats["fired"] = 1
        self.decisions.append(self.root)
        self.pending = best.steps[1:]
        return next(a for a in view.legal_actions if (a.kind, a.target) == best.steps[0])

    def continue_route(self, view, stock, own, rivals, peak):
        if (
            view.context.turn_number > self.root["turn"] + 12
            or view.own_victory_points >= self.root["own"] + 2
            or peak > 8
        ):
            self.pending = ()
            return stock
        kind, target = self.pending[0]
        buildings = {b.vertex: b for b in view.buildings}
        if kind == CITY:
            valid = (
                own.cities_left > 0
                and target in buildings
                and buildings[target].owner == own.player_id
                and buildings[target].level == 1
            )
        elif kind == SETTLE:
            valid = own.settlements_left > 0 and target in connected_settlement_sites(
                view.board, view.buildings, view.roads, own.player_id
            )
        else:
            valid = (
                not own.has_longest_road
                and own.roads_left > 0
                and target
                in connectable_road_edges(view.board, view.buildings, view.roads, own.player_id)
                and wins_road(view, (target,), rivals)
            )
        if not valid:
            self.stats["abandoned"] += 1
            self.pending = ()
            return stock
        matches = [a for a in view.legal_actions if (a.kind, a.target) == (kind, target)]
        if matches:
            self.pending = self.pending[1:]
            self.stats["followed"] += 1
            self.stats["follow_override"] += int(matches[0] is not stock)
            return matches[0]
        if (
            stock.kind == ROAD
            and not own.has_longest_road
            and wins_road(view, (stock.target,), rivals)
        ):
            return stock
        if peak < 8 and stock.kind in (ROAD, "BUY_DEVELOPMENT_CARD"):
            _, _, ratios, income = economic(view)
            eta = first_affordable(
                np.asarray(view.hand) + income, np.array(PUBLIC_BUILD_COSTS[kind]), ratios
            )
            end = next((a for a in view.legal_actions if a.kind == "END_TURN"), None)
            if end is not None and (eta <= 1).mean() >= 0.5:
                self.stats["saved"] += 1
                return end
        return stock
