"""Choose a named expansion when equally long, equally costly roads gain the same award."""

from collections import Counter

import numpy as np

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_roads import _routes
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import _context_supported
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.planner.road_plan_value import (
    HORIZON,
    ROAD_COST,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    city_times,
    maritime_ratios,
    settlement_payment,
)
from colonist_rl.race_ssl import _per_roll
from colonist_rl.settlement_sites import connected_settlement_sites

STANDARD = RulesConfig.standard()


def equivalent_edges(view, stock):
    """Roads add no rival pieces or cut another network. The focal trail sets the award."""
    own = view.players[view.player_id]
    if own.has_longest_road:
        return None
    rival = max(p.longest_road for p in view.players if p.player_id != view.player_id)
    needed = max(5, rival + 1)
    roads = [r.edge for r in view.roads if r.owner == view.player_id]
    if len(roads) + 1 < needed:
        return None
    blocks = tuple(sorted(b.vertex for b in view.buildings if b.owner != view.player_id))

    def length(e):
        return _trail(view.board, tuple(sorted((*roads, e))), blocks)

    stock_length = length(stock.target)
    if stock_length < needed:
        return None
    same = sorted(
        a.target
        for a in view.legal_actions
        if a.kind == "BUILD_ROAD" and length(a.target) == stock_length
    )
    return stock_length, same


def site_options(view, edges):
    """Price only sites for which this first edge saves one road on a shortest legal path."""
    board = board_production(view.board)
    seat = view.player_id
    own = view.players[seat]
    homes = [b.vertex for b in view.buildings if b.owner == seat]
    ratios = maritime_ratios(board.ports, homes)
    income = np.zeros((13, len(view.hand)), dtype=int)
    income[2:] = _per_roll(view, seat)
    holdings = np.asarray(view.hand) + _own_turn_income(income)
    threats = set()
    for p in view.players:
        if p.player_id != seat and p.settlements_left and p.resource_count >= 4:
            for v in connected_settlement_sites(
                view.board, view.buildings, view.roads, p.player_id
            ):
                threats.add(v)
                threats.update(board.edges_by_neighbor[v])

    best = {edge: None for edge in edges}
    costs = {}
    blocked = view.board.tiles[view.robber_tile]
    for v, paths in _routes(view, min(3, own.roads_left)).items():
        n = len(paths[0])
        if not n:
            continue
        paths = [p for p in paths if len(p) == n and p[0] in best]
        if not paths:
            continue
        if n not in costs:
            costs[n] = settlement_payment(holdings, SETTLEMENT_COST + n * ROAD_COST, ratios)
        first, paid = costs[n]
        prob = float(np.mean(first <= 5))
        if prob < 0.5 or (v in threats and first[0] > 0):
            continue
        # These are the root player's current production and port terms until it settles.
        produced = board.by_site_and_roll[v].copy()
        if blocked.number and v in view.board.tile_vertices[view.robber_tile]:
            produced[blocked.number, RESOURCES.index(blocked.resource)] -= 1
        new_ratios = maritime_ratios(board.ports, (*homes, v))
        if own.cities_left:
            upgrades = city_times(holdings, _own_turn_income(produced), first, paid, new_ratios)
        else:
            upgrades = HORIZON
        value = float(np.mean(2 * HORIZON - first - upgrades))
        for path in paths:
            prev = best[path[0]]
            candidate = {
                "site": v,
                "path": list(path),
                "value": value,
                "funded_by_five": prob,
                "mean_own_turns_capped": float(first.mean()),
            }
            rank = lambda s: (-s["value"], len(s["path"]), s["site"], s["path"])
            if prev is None or rank(candidate) < rank(prev):
                best[path[0]] = candidate
    return best


class AwardRoadPolicy(PlannerPolicy):
    """A single voluntary road change per game. Every later move and offer uses ordinary v8."""

    def __init__(self, *, shadow=False):
        super().__init__()
        self.shadow = shadow
        self.stats = Counter()
        self.decisions = []
        self.menus = []

    def act(self, view):
        stock = super().act(view)
        if (
            self.decisions
            or stock.kind != "BUILD_ROAD"
            or view.rules != STANDARD
            or len(view.players) != 4
            or not _context_supported(view)
        ):
            return stock
        self.stats["paid_stock_roads"] += 1
        pool = equivalent_edges(view, stock)
        if not pool:
            return stock
        self.stats["acquiring_award"] += 1
        length, edges = pool
        if len(edges) < 2:
            return stock
        self.stats["equal_award_roads"] += 1
        root = {
            "version": view.context.version,
            "turn": view.context.turn_number,
            "own": view.own_victory_points,
            "rival_max": max(
                p.victory_points for p in view.players if p.player_id != view.player_id
            ),
            "length": length,
            "equal_roads": edges,
            "stock": stock.target,
            "selected": stock.target,
            "options": [],
        }
        self.menus.append(root)
        if (
            root["own"] >= 7
            or root["rival_max"] >= 9
            or not view.players[view.player_id].settlements_left
            or self._finisher.certified_action is stock
            or immediate_win_action(view) is not None
            or getattr(self._economy, "committed_action", None) is stock
        ):
            root["status"] = "protected"
            return stock
        self.stats["eligible"] += 1
        options = site_options(view, edges)
        root["options"] = [{"edge": e, "site_plan": p} for e, p in options.items()]
        value = {e: p["value"] if p else 0.0 for e, p in options.items()}
        leaders = [e for e in edges if value[e] == max(value.values())]
        if len(leaders) != 1 or value[leaders[0]] - value[stock.target] < 0.5:
            root["status"] = "insufficient_advantage"
            return stock
        selected = leaders[0]
        root.update(status="switch", selected=selected, target=options[selected]["site"])
        if self.shadow:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(root)
        return next(
            a for a in view.legal_actions if a.kind == "BUILD_ROAD" and a.target == selected
        )
