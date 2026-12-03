"""Choose a payable settlement or city by the building point it leaves available next."""

from collections import Counter

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, Building
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_followthrough import (
    DestinationFollowThrough,
    _cuts_rival_road,
    _loses_same_turn_points,
)
from colonist_rl.planner.road_plan_value import (
    HORIZON,
    ROAD_COST,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    first_affordable,
    maritime_ratios,
)
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

CITY = "BUILD_CITY"
SETTLE = "BUILD_SETTLEMENT"
CITY_COST = np.asarray(PUBLIC_BUILD_COSTS[CITY])


def rival_denial(view, buildings, board):
    """Vertices an opponent could occupy or exclude from its current road network."""
    threatened = set()
    for rival in view.players:
        if rival.player_id == view.player_id or not rival.settlements_left:
            continue
        for site in connected_settlement_sites(view.board, buildings, view.roads, rival.player_id):
            threatened.add(site)
            threatened.update(board.edges_by_neighbor[site])
    return threatened


def income_at(view, board, site):
    production = board.by_site_and_roll[site]
    tile = view.board.tiles[view.robber_tile]
    if tile.number and site in view.board.tile_vertices[view.robber_tile]:
        production = production.copy()
        production[tile.number, RESOURCES.index(tile.resource)] -= 1
    return _own_turn_income(production)


def wait_for_point(view, actor, board, income, holdings, action):
    """Pay now, then compare future city, connected settlement and one-road settlement."""
    site = action.target
    city = action.kind == CITY
    buildings = tuple(b for b in view.buildings if b.vertex != site) + (
        Building(site, view.player_id, 2 if city else 1),
    )
    remaining = holdings + income - (CITY_COST if city else SETTLEMENT_COST)
    mine = [b for b in buildings if b.owner == view.player_id]
    ratios = maritime_ratios(board.ports, [b.vertex for b in mine])
    wait = np.full(remaining.shape[0], HORIZON)
    if actor.cities_left > int(city) and any(b.level == 1 for b in mine):
        wait = first_affordable(remaining, CITY_COST, ratios)

    direct = set()
    one_road = set()
    if actor.settlements_left + (1 if city else -1) > 0:
        direct.update(connected_settlement_sites(view.board, buildings, view.roads, view.player_id))
        if actor.roads_left:
            edges = connectable_road_edges(view.board, buildings, view.roads, view.player_id)
            one_road = {vertex for edge in edges for vertex in view.board.edges[edge]}
            one_road.difference_update(settlement_exclusion(view.board, buildings), direct)

    threatened = rival_denial(view, buildings, board)
    for sites, cost in ((direct, SETTLEMENT_COST), (one_road, SETTLEMENT_COST + ROAD_COST)):
        if sites:
            when = first_affordable(remaining, cost, ratios)
            if sites <= threatened:
                # A contested site is dependable only when we can pay for it on this turn.
                when = np.where(when == 0, 0, HORIZON)
            wait = np.minimum(wait, when)
    return {
        "mean_wait": float(wait.mean()),
        "safe_connected_sites": sorted(direct - threatened),
        "safe_one_road_sites": sorted(one_road - threatened),
    }


class ExpansionPurchases(DestinationFollowThrough):
    """Run only inside the release planner's uncommitted destination/settlement branch."""

    def __init__(self):
        super().__init__()
        self.stats = Counter()
        self.decisions = []

    def _settle(self, view, ordinary, previous, legal):
        stock = super()._settle(view, ordinary, previous, legal)
        self.stats["settlement_decisions"] += 1
        if view.own_victory_points >= 7 or any(
            p.victory_points >= 9 for p in view.players if p.player_id != view.player_id
        ):
            self.stats["near_finish"] += 1
            return stock
        options = [a for a in view.legal_actions if a.kind in (SETTLE, CITY)]
        if len(options) < 2:
            self.stats["sole_purchase"] += 1
            return stock
        board = board_production(view.board)
        if _cuts_rival_road(view, stock.target) or stock.target in rival_denial(
            view, view.buildings, board
        ):
            self.stats["protected_site"] += 1
            return stock
        self.stats["eligible"] += 1
        actor = next(p for p in view.players if p.player_id == view.player_id)
        sites = {a.target for a in options}
        sites.update(b.vertex for b in view.buildings if b.owner == view.player_id)
        by_site = {site: income_at(view, board, site) for site in sites}
        holdings = np.asarray(view.hand) + sum(
            b.level * by_site[b.vertex] for b in view.buildings if b.owner == view.player_id
        )
        forecasts = {
            a: wait_for_point(view, actor, board, by_site[a.target], holdings, a) for a in options
        }
        selected = min(
            options,
            key=lambda a: (forecasts[a]["mean_wait"], a != stock, a.kind != SETTLE, a.target),
        )
        if selected == stock:
            self.stats["stock_fastest_or_tied"] += 1
            return stock
        if _loses_same_turn_points(view, stock, selected):
            self.stats["protected_scoring_sequence"] += 1
            return stock

        reason = "settle_other_site" if selected.kind == SETTLE else "upgrade_city"
        self.stats["fired"] += 1
        self.stats[reason] += 1
        self.decisions.append(
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "target": stock.target,
                "previous_target": previous,
                "points": view.own_victory_points,
                "hand": list(view.hand),
                "stock": {"kind": stock.kind, "target": stock.target, **forecasts[stock]},
                "selected": {
                    "kind": selected.kind,
                    "target": selected.target,
                    **forecasts[selected],
                },
                "reason": reason,
            }
        )
        if selected.kind == SETTLE:
            self.target, self.route, self.source = selected.target, (), "expansion"
            self._alternate = None
        # A city keeps the connected settlement nomination available for the next decision.
        return self._record(ordinary, selected, previous, reason)


class ExpansionChoicePlanner(PlannerPolicy):
    """Experimental v8 with the released learned proposer and a different paid-site choice."""

    def __init__(self):
        super().__init__()
        self.destination_plan = ExpansionPurchases()
        self.stats = self.destination_plan.stats
        self.decisions = self.destination_plan.decisions
        self.identity += "+expansion-choice"
