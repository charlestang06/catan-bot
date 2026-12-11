"""Compare named purchases and award routes over common future production rolls."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import RESOURCES, Action, Observation
from ..settlement_sites import connectable_road_edges, connected_settlement_sites
from .destination_roads import _routes
from .public_turn_planner import _context_supported
from .road_plan_value import board_production, maritime_ratios

ROAD = "BUILD_ROAD"
SITE = "BUILD_SETTLEMENT"
CITY = "BUILD_CITY"
CARD = "BUY_DEVELOPMENT_CARD"
AWARD = "LONGEST_ROAD"
BANK = "MARITIME_TRADE"
WAIT = "END_TURN"
_STANDARD = RulesConfig.standard()
_HORIZON = 6
_SAMPLES = 24
# Independent of the actual board seed and dice. Share the counterfactual futures
# between every candidate. A future own turn follows four individual rolls.
_DICE = np.random.default_rng(6175339).integers(1, 7, (2, _SAMPLES, _HORIZON * 4)).sum(axis=0)
_PIPS = np.array([0, 0, 1, 2, 3, 4, 5, 0, 5, 4, 3, 2, 1])


@dataclass(frozen=True)
class Plan:
    kind: str
    target: int | None
    first_edge: int | None
    roads: int
    payoff: float
    path: tuple[int, ...] = ()
    award_length: int = 0


@dataclass(frozen=True)
class Quote:
    plan: Plan
    action: Action
    value: float
    reached: float


@lru_cache(maxsize=1024)
def _award_paths(board, buildings, roads, actor, target, stock):
    """Missing edges on a shortest winning trail for each possible first edge."""
    own = {r.edge for r in roads if r.owner == actor}
    limit = min(3, stock)
    if not limit or len(own) + limit < target:
        return {}
    enemy = {r.edge for r in roads if r.owner != actor}
    blocked = {b.vertex for b in buildings if b.owner != actor}
    firsts = frozenset(connectable_road_edges(board, buildings, roads, actor))
    links = board_production(board).edges_by_neighbor
    best = {}

    def walk(vertex, length, used, missing):
        if length == target:
            for edge in missing:
                if edge in firsts and (edge not in best or len(missing) < len(best[edge])):
                    best[edge] = missing
            return
        if length and vertex in blocked:
            return
        for other, edge in links[vertex].items():
            bit = 1 << edge
            if used & bit or edge in enemy:
                continue
            if edge in own:
                walk(other, length + 1, used | bit, missing)
            elif len(missing) < limit:
                walk(other, length + 1, used | bit, (*missing, edge))

    # Trails may begin at an opposing building, which is allowed as an endpoint.
    for start in range(len(links)):
        walk(start, 0, 0, ())
    return best


@lru_cache(maxsize=1024)
def _award_edges(board, buildings, roads, actor, target, stock):
    """Minimum number of added roads per legal starting edge."""
    return {edge: len(path) for edge, path in _award_paths(board, buildings, roads, actor, target, stock).items()}


def _plans(view, own, rivals, board, rates, ratios, *, include_development):
    """Alternative uses of the same hand. A named site and an award can share a road."""
    roofs = [b for b in view.buildings if b.owner == view.player_id]
    routes = _routes(view, min(2, own.roads_left)) if own.settlements_left else {}
    threatened = set()
    for rival in rivals:
        if rival.settlements_left and rival.resource_count >= 4:
            for site in connected_settlement_sites(
                view.board, view.buildings, view.roads, rival.player_id
            ):
                threatened.add(site)
                threatened.update(board.edges_by_neighbor[site])
    weights = 1.0 + 0.5 / np.sqrt(1.0 + rates)
    quality = (board.pips @ weights) / 13.0
    homes = [b.vertex for b in roofs]
    site_values = {}
    by_edge = defaultdict(float)
    plans = []
    for site, paths in routes.items():
        next_ratios = (
            maritime_ratios(board.ports, (*homes, site)) if site in board.ports else ratios
        )
        port = float(rates @ (1 / next_ratios - 1 / ratios))
        benefit = 1.0 + 0.78 * quality[site] + 0.16 * port
        site_values[site] = benefit
        for path in paths:
            first = path[0] if path else None
            value = benefit * (0.77 if site in threatened and path else 1.0)
            # Paid roads use two cards that cannot buy later points after this
            # project completes. Price the extra materials of longer routes.
            plans.append(Plan(SITE, site, first, len(path), value - 0.16 * len(path), path))
    connected = {site for site, paths in routes.items() if not paths[0]}
    for site, paths in routes.items():
        # Adjacent potential settlements are mutually exclusive. When the new
        # endpoint closes a connected alternative, only its improvement counts.
        exclusions = connected.intersection(board.edges_by_neighbor[site])
        prior_value = max((site_values[v] for v in exclusions), default=0.0)
        for path in paths:
            if len(path) == 1:
                by_edge[path[0]] = max(by_edge[path[0]], site_values[site] - prior_value)
    if own.cities_left:
        for building in roofs:
            if building.level == 1:
                plans.append(
                    Plan(CITY, building.vertex, None, 0, 1.0 + 0.78 * quality[building.vertex])
                )
    if include_development:
        # Five VP cards and fourteen Knights in the starting deck. Opposing
        # Knight counts and our already-held Knights affect the next draw's use.
        rival_knights = max(r.played_knights for r in rivals)
        needed = max(3, rival_knights + 1) - own.played_knights - view.development[0]
        card_payoff = 0.68 if own.has_largest_army else 0.68 + 0.67 / max(1, needed)
        plans.append(Plan(CARD, None, None, 0, card_payoff))
    if not own.has_longest_road:
        rival_length = max(r.longest_road for r in rivals)
        target = max(5, rival_length + 1)
        # A threshold reached on a tie is awarded when there is no current
        # holder only if the new trail is uniquely longest.
        retention = 0.88 if rival_length + 1 >= target else 1.0
        additions = _award_paths(
            view.board, view.buildings, view.roads, view.player_id, target, own.roads_left
        )
        for edge, path in additions.items():
            # Opening a producing alternative accumulates no immediate point.
            # Credit its option value once, only on the road that actually opens it.
            value = 2.0 * retention - 0.16 * len(path) + 0.24 * by_edge[edge]
            plans.append(Plan(AWARD, None, edge, len(path), value, (edge, *(e for e in path if e != edge)), target))
    return plans


def plan_cost(plan: Plan):
    base = (0, 0, 0, 0, 0) if plan.kind == AWARD else PUBLIC_BUILD_COSTS[plan.kind]
    return (base[0] + plan.roads, base[1] + plan.roads, *base[2:])


def _arrival(view, production, robber_loss, ratios, recipes):
    # The present robber stays until the next simulated seven. Following robber
    # destinations, private transfers and opponents' choices are unmodeled.
    blocked = np.cumsum(_DICE == 7, axis=1) == 0
    gains = production[_DICE] - robber_loss[_DICE] * blocked[:, :, None]
    cumulative = np.cumsum(gains, axis=1)[:, 3::4]
    holdings = np.concatenate((np.zeros_like(cumulative[:, :1]), cumulative), axis=1) + view.hand
    # A rival one Knight away from taking Army threatens two additional
    # points with an old card. This is risk, not knowledge of the held face.
    opponents = [p for p in view.players if p.player_id != view.player_id]
    army_threshold = (
        max(3, max(p.played_knights for p in view.players if p.has_largest_army) + 1)
        if any(p.has_largest_army for p in view.players)
        else 3
    )
    imminent = any(
        p.victory_points >= 7
        and p.development_count
        and not p.has_largest_army
        and p.played_knights + 1 >= army_threshold
        for p in opponents
    )
    discount = 0.68 if imminent else 0.83 if max(p.victory_points for p in opponents) >= 7 else 0.88
    ages = np.arange(_HORIZON + 1)
    results = {}
    for cost in recipes:
        balance = holdings - cost
        affordable = (np.maximum(balance, 0) // ratios).sum(-1) >= np.maximum(-balance, 0).sum(-1)
        possible = affordable.any(axis=1)
        first = np.where(possible, affordable.argmax(axis=1), 0)
        results[cost] = (float(np.mean(possible * discount ** ages[first])), float(possible.mean()))
    return results


def _next_action(view, plan, direct, bank, wait):
    key = (ROAD, plan.first_edge) if plan.first_edge is not None else (plan.kind, plan.target)
    if key in direct:
        return direct[key]
    cost = PUBLIC_BUILD_COSTS[key[0]]
    missing = sum(max(0, c - h) for h, c in zip(view.hand, cost))
    eligible = []
    for action in bank:
        # Only exchange surplus, and only fund an action fully payable after
        # this exchange. Keeping a speculative donor is otherwise more flexible.
        after = tuple(h - g + r for h, g, r in zip(view.hand, action.give, action.receive))
        if missing and all(h >= c for h, c in zip(after, cost)):
            eligible.append(action)
    if eligible:
        return min(eligible, key=lambda a: (sum(a.give), a.give, a.receive))
    return wait


def evaluate_plans(view: Observation, ordinary: Action, previous=None):
    """Score proposals at an actual, already-rolled market/build decision."""
    if (
        view.rules != _STANDARD
        or not _context_supported(view)
        or ordinary.kind not in (ROAD, BANK, WAIT, CARD)
        or not 3 <= view.own_victory_points <= 6
        or len(view.legal_actions) < 2
    ):
        return []
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != own.player_id)
    if max(p.victory_points for p in rivals) >= 9:
        return []
    direct = {(a.kind, a.target): a for a in view.legal_actions if a.kind != BANK}
    wait = direct.get((WAIT, None))
    if wait is None:
        return []
    if not any(a.kind == ROAD for a in view.legal_actions) and not connected_settlement_sites(
        view.board, view.buildings, view.roads, own.player_id
    ):
        return []
    return _score_plans(
        view, own, rivals, direct, wait, previous,
        include_development=any(a.kind == CARD for a in view.legal_actions),
    )


def strategic_goals(view: Observation) -> list[Quote]:
    """Rank named board goals, including those beyond the current hand."""
    if not _context_supported(view) or len(view.players) < 2:
        return []
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != own.player_id)
    direct = {(a.kind, a.target): a for a in view.legal_actions if a.kind != BANK}
    wait = direct.get((WAIT, None))
    if wait is None:
        return []
    return _score_plans(view, own, rivals, direct, wait, None, include_development=False)


def board_goals(view: Observation) -> list[Plan]:
    """Enumerate follow-up projects from an already projected board and piece supply."""
    own = next(p for p in view.players if p.player_id == view.player_id)
    rivals = tuple(p for p in view.players if p.player_id != view.player_id)
    board = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == view.player_id]
    rates = sum((board.pips[b.vertex] * b.level for b in homes), start=np.zeros(5))
    return _plans(view, own, rivals, board, rates, maritime_ratios(board.ports, [b.vertex for b in homes]),
                  include_development=False)


def _score_plans(view, own, rivals, direct, wait, previous, *, include_development):
    board = board_production(view.board)
    own_homes = [b for b in view.buildings if b.owner == own.player_id]
    production = np.zeros((13, 5), dtype=int)
    robber_loss = np.zeros_like(production)
    robber = view.board.tiles[view.robber_tile]
    for home in own_homes:
        production += board.by_site_and_roll[home.vertex] * home.level
        if robber.number and home.vertex in view.board.tile_vertices[robber.id]:
            robber_loss[robber.number, RESOURCES.index(robber.resource)] += home.level
    ratios = maritime_ratios(board.ports, [b.vertex for b in own_homes])
    plans = _plans(view, own, rivals, board, _PIPS @ production, ratios, include_development=include_development)
    if not plans:
        return []
    chances = _arrival(view, production, robber_loss, ratios, {plan_cost(plan) for plan in plans})
    bank = [a for a in view.legal_actions if a.kind == BANK]
    quotes = []
    for plan in plans:
        action = _next_action(view, plan, direct, bank, wait)
        payoff, reached = chances[plan_cost(plan)]
        if action is wait and sum(view.hand) > view.rules.robber_discard_threshold:
            payoff *= 0.86
        # Re-evaluate the previous intent; retain it only in a close comparison.
        persistent = 0.025 if (plan.kind, plan.target, plan.first_edge) == previous else 0.0
        quotes.append(Quote(plan, action, payoff * plan.payoff + persistent, reached))
    return quotes


class PlanningMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.planning_counts = Counter()
        self.planning_intent = None
        self.planning_last = None

    def act(self, view):
        ordinary = super().act(view)
        if (
            getattr(self._finisher, "certified_action", None) is ordinary
            or getattr(self._economy, "committed_action", None) is ordinary
        ):
            return ordinary
        quotes = evaluate_plans(view, ordinary, self.planning_intent)
        if not quotes:
            return ordinary
        self.planning_counts["quoted"] += 1
        best = max(quotes, key=lambda q: (q.value, q.action == ordinary))
        incumbent = max((q.value for q in quotes if q.action == ordinary), default=0.0)
        self.planning_last = (best, incumbent, ordinary)
        if not best.reached or best.value < incumbent + 0.12:
            return ordinary
        self.planning_intent = (best.plan.kind, best.plan.target, best.plan.first_edge)
        self.planning_counts["changed"] += 1
        self.planning_counts[f"{ordinary.kind}->{best.action.kind}"] += 1
        self.planning_counts[f"plan:{best.plan.kind}"] += 1
        return best.action
