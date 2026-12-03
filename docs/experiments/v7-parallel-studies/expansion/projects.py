"""Compare v7's live named expansion with competing purchases using public evidence."""

from __future__ import annotations

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES
from colonist_rl.incoming_trade_risk import possible_trade_hands
from colonist_rl.planner.destination_followthrough import _cuts_rival_road, _preserves_road_award
from colonist_rl.planner.destination_roads import _routes
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.monopoly_policy import _development_points, _unseen_development
from colonist_rl.planner.road_plan_value import (
    HORIZON,
    ROAD_COST,
    ROLLS,
    SETTLEMENT_COST,
    _own_turn_income,
    board_production,
    first_affordable,
    maritime_ratios,
    settlement_payment,
)
from colonist_rl.settlement_sites import connected_settlement_sites

CITY = np.array(PUBLIC_BUILD_COSTS["BUILD_CITY"])
CARD = np.array(PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"])
PATH = np.arange(len(ROLLS))
TIME = np.arange(HORIZON)


def site_income(view, site):
    board = board_production(view.board)
    income = board.by_site_and_roll[site]
    if site in view.board.tile_vertices[view.robber_tile]:
        tile = view.board.tiles[view.robber_tile]
        if tile.number:
            income = income.copy()
            income[tile.number, RESOURCES.index(tile.resource)] -= 1
    return _own_turn_income(income)


def race_clocks(view, target, unseen):
    board = board_production(view.board)
    finish = np.full(len(PATH), HORIZON)
    denial = np.full(len(PATH), HORIZON)
    for rival in view.players:
        seat = rival.player_id
        if seat == view.player_id:
            continue
        hands = possible_trade_hands(view, seat)
        if not hands:
            return None
        # Evenly spaced ranks from that opponent's public resource support.
        index = ((PATH * 13 + 7 * seat) % len(PATH) + 0.5) * len(hands) / len(PATH)
        holdings = np.asarray(hands)[index.astype(int), None, :]
        buildings = [b for b in view.buildings if b.owner == seat]
        income = sum(b.level * site_income(view, b.vertex) for b in buildings)
        holdings = holdings + income
        ratios = maritime_ratios(board.ports, [b.vertex for b in buildings])
        sites = set(connected_settlement_sites(view.board, view.buildings, view.roads, seat))
        can_settle = rival.settlements_left and sites
        first = np.full(len(PATH), HORIZON)
        if can_settle:
            settle = first_affordable(holdings, SETTLEMENT_COST, ratios)
            if target in sites or any(v in sites for v in board.edges_by_neighbor[target]):
                denial = np.minimum(denial, settle)
            first = np.minimum(first, settle)
        if rival.cities_left and any(b.level == 1 for b in buildings):
            first = np.minimum(first, first_affordable(holdings, CITY, ratios))
        distribution = _development_points(view, rival, unseen)
        points, prob = zip(*sorted(distribution.items()), strict=True)
        ranks = (((PATH * 19 + seat * 5) % len(PATH)) + 0.5) / len(PATH)
        bonus = np.asarray(points)[np.searchsorted(np.cumsum(prob), ranks)]
        missing = np.maximum(0, 10 - rival.victory_points - bonus)
        # After one actual recipe, each additional point is approximated at 4.5 cards.
        rate = max(0.25, float(income[:, -1, :].sum(axis=1).mean()) / (HORIZON - 1))
        own_turns = np.where(missing == 0, 0, first + np.ceil(4.5 * (missing - 1) / rate))
        finish = np.minimum(finish, own_turns.astype(int))
    return finish, denial


def next_purchase(holdings, first, paid, extra, cost, ratios):
    index = np.minimum(first, HORIZON - 1)
    after = paid[:, None, :] + holdings - holdings[PATH, index, None, :]
    after = after + extra - extra[PATH, index, None, :]
    after[TIME[None, :] < first[:, None]] = -100
    return first_affordable(after, cost, ratios)


def decide(view, actor, base):
    ctx = view.context
    target = actor.destination_plan.target
    if (
        target is None
        or not 2 <= view.own_victory_points <= 8
        or ctx.kind not in {"TURN", "PLAY_TURN"}
        or not ctx.has_rolled
        or ctx.turn_owner != view.player_id
        or ctx.free_roads
        or ctx.offer is not None
        or ctx.discard_remaining
        or actor._finisher.certified_action is base
        or actor._economy.committed_action is base
    ):
        return None
    own = next(p for p in view.players if p.player_id == view.player_id)
    if not own.settlements_left or (
        view.own_victory_points >= 8 and immediate_win_action(view) is not None
    ):
        return None
    by_kind = {}
    for action in view.legal_actions:
        by_kind.setdefault(action.kind, []).append(action)
    roads = {a.target: a for a in by_kind.get("BUILD_ROAD", ())}
    cities = {a.target: a for a in by_kind.get("BUILD_CITY", ())}
    settlements = {a.target: a for a in by_kind.get("BUILD_SETTLEMENT", ())}
    if (
        not (roads or target in settlements)
        or (base.kind == "BUILD_SETTLEMENT" and _cuts_rival_road(view, base.target))
        or (
            base.kind == "BUILD_ROAD"
            and own.has_longest_road
            and _preserves_road_award(view, own, base.target)
        )
    ):
        return None
    if target in settlements:
        expansion, path = settlements[target], ()
    else:
        paths = _routes(view, min(3, own.roads_left)).get(target, ())
        if not paths or not paths[0]:
            return None
        paths = [p for p in paths if p[0] in roads]
        if not paths:
            return None
        path = min(paths, key=lambda p: (len(p), p != actor.destination_plan.route, p))
        expansion = roads[path[0]]
    board = board_production(view.board)
    buildings = [b for b in view.buildings if b.owner == view.player_id]
    homes = [b.vertex for b in buildings if b.level == 1]
    owned = [b.vertex for b in buildings]
    ratios = maritime_ratios(board.ports, owned)
    cost_gap = CITY - np.asarray(view.hand)
    bank_funded = (np.maximum(-cost_gap, 0) // ratios).sum() >= np.maximum(cost_gap, 0).sum()
    city_site = (
        max(homes, key=lambda v: (board.pips[v].sum(), -v)) if homes and own.cities_left else None
    )
    options = {"expansion": expansion}
    if city_site in cities:
        options["city"] = cities[city_site]
    elif city_site is not None and 1 <= np.maximum(cost_gap, 0).sum() <= 2 and not bank_funded:
        options["save_city"] = by_kind["END_TURN"][0]
    if by_kind.get("BUY_DEVELOPMENT_CARD"):
        options["card"] = by_kind["BUY_DEVELOPMENT_CARD"][0]
    award = [
        a
        for a in roads.values()
        if not own.has_longest_road and _preserves_road_award(view, own, a.target)
    ]
    if award:
        options["road_award"] = min(award, key=lambda a: (a != base, a.target))
    leader = max((p.played_knights for p in view.players if p.has_largest_army), default=2)
    if (
        by_kind.get("PLAY_KNIGHT_CARD")
        and not own.has_largest_army
        and own.played_knights >= leader
    ):
        options["army"] = by_kind["PLAY_KNIGHT_CARD"][0]
    if len(set(options.values())) < 2 or base not in options.values():
        return None
    unseen = _unseen_development(view)
    clocks = race_clocks(view, target, unseen)
    if clocks is None:
        return None
    finish, denial = clocks

    # A post-roll action now precedes rival actions. A later own-turn purchase loses exact ties.
    def value(times, site=False):
        live = (times == 0) | (times < finish)
        if site:
            live &= (times == 0) | (times < denial)
        return np.where((times < HORIZON) & live, 0.88**times, 0.0)

    holdings = np.asarray(view.hand) + sum(b.level * site_income(view, b.vertex) for b in buildings)
    route_cost = SETTLEMENT_COST + len(path) * ROAD_COST
    target_income = site_income(view, target)
    target_ratios = maritime_ratios(board.ports, (*owned, target))
    settle, spare = settlement_payment(holdings, route_cost, ratios)
    first_settle = value(settle, site=True)
    scores = {"expansion": float(first_settle.mean())}
    if own.cities_left:
        follow = next_purchase(holdings, settle, spare, target_income, CITY, target_ratios)
        scores["expansion"] += float((value(follow) * (first_settle > 0)).mean())
    for name in options.keys() & {"city", "save_city"}:
        city, spare = settlement_payment(holdings, CITY, ratios)
        after = next_purchase(
            holdings, city, spare, site_income(view, city_site), route_cost, ratios
        )
        scores[name] = float((value(city) + value(after, site=True)).mean())
    if "card" in options:
        left = holdings - CARD
        next_site = value(first_affordable(left, route_cost, ratios), site=True)
        next_city = (
            value(first_affordable(left, CITY, ratios))
            if city_site is not None
            else np.zeros(len(PATH))
        )
        vp, knight, other = unseen
        total = max(1, vp + knight + other)
        army = not own.has_largest_army and own.played_knights >= leader
        scores["card"] = float(
            np.maximum(next_city, next_site).mean()
            + vp / total
            + 2 * army * knight / total * value(np.ones(len(PATH), dtype=int)).mean()
        )
    for name in options.keys() & {"road_award", "army"}:
        scores[name] = 2.0
    best = max(options, key=lambda name: (scores[name], options[name] == base))
    return (
        options,
        best,
        {
            "site": target,
            "route": list(path),
            "city_site": city_site,
            "hand": list(view.hand),
            "own_points": view.own_victory_points,
            "visible_points": [p.victory_points for p in view.players],
            "settle_p_before_end_or_denial": float((first_settle > 0).mean()),
            "mean_rival_horizon": float(finish.mean()),
            "scores": scores,
        },
    )
