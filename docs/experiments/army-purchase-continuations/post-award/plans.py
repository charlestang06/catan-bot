"""Executable short commitments to a named build, given a public post-award view."""

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

CITY, SETTLE, ROAD = "BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD"
PLANS = ("stock", "city", "site")
SPENDS = {CITY, SETTLE, ROAD, "BUY_DEVELOPMENT_CARD", "MARITIME_TRADE", "END_TURN"}


def gap(hand, cost, rates):
    missing = sum(max(0, c - h) for h, c in zip(hand, cost, strict=True))
    exchanges = sum(
        max(0, h - c) // int(rate) for h, c, rate in zip(hand, cost, rates, strict=True)
    )
    return max(0, missing - exchanges)


def funding_trade(v, cost, rates):
    if gap(v.hand, cost, rates) > 0:
        return None
    trades = []
    for a in v.legal_actions:
        if a.kind != "MARITIME_TRADE":
            continue
        if any(n and h - n < c for h, n, c in zip(v.hand, a.give, cost, strict=True)):
            continue
        if not any(n and h < c for n, h, c in zip(a.receive, v.hand, cost, strict=True)):
            continue
        after = tuple(h - g + r for h, g, r in zip(v.hand, a.give, a.receive, strict=True))
        if not gap(after, cost, rates):
            trades.append(a)
    return min(trades, key=lambda a: (sum(a.give), a.give, a.receive), default=None)


class BuildPlan:
    def __init__(self, kind, targets, start):
        self.kind, self.targets, self.start = kind, targets, start
        self.closed = kind == "stock"

    def act(self, actor, v, stock):
        if self.closed:
            return stock
        ctx = v.context
        if ctx.turn_number > self.start + 8:
            self.closed = True
            return stock
        if (
            ctx.kind != "PLAY_TURN"
            or not ctx.has_rolled
            or ctx.turn_owner != v.player_id
            or ctx.free_roads
            or ctx.offer
            or stock.kind not in SPENDS
        ):
            return stock
        if actor._finisher.certified_action is stock or immediate_win_action(v) is stock:
            return stock
        homes = {b.vertex: b for b in v.buildings}
        own = next(p for p in v.players if p.player_id == v.player_id)
        rates = maritime_ratios(
            board_production(v.board).ports,
            (b.vertex for b in v.buildings if b.owner == v.player_id),
        )
        access = False
        if self.kind == "city":
            kind, target = CITY, self.targets["city"]
            b = homes.get(target)
            valid = bool(own.cities_left and b and b.owner == v.player_id and b.level == 1)
        else:
            kind, target = SETTLE, self.targets["site"]
            valid = own.settlements_left and target not in settlement_exclusion(
                v.board, v.buildings
            )
            if valid and target not in connected_settlement_sites(
                v.board, v.buildings, v.roads, v.player_id
            ):
                edge = self.targets["edge"]
                valid = own.roads_left and edge in connectable_road_edges(
                    v.board, v.buildings, v.roads, v.player_id
                )
                if valid:
                    kind, target, access = ROAD, edge, True
        if not valid:
            self.closed = True
            return stock
        cost = PUBLIC_BUILD_COSTS[kind]
        if access:
            cost = tuple(a + b for a, b in zip(cost, PUBLIC_BUILD_COSTS[SETTLE], strict=True))
        remain = gap(v.hand, cost, rates)
        build = next((a for a in v.legal_actions if a.kind == kind and a.target == target), None)
        if build and (not access or remain <= 1):
            self.closed = not access
            return build
        trade = funding_trade(v, cost, rates)
        if trade:
            return trade
        if remain <= 2:
            return next((a for a in v.legal_actions if a.kind == "END_TURN"), stock)
        return stock
