"""Rank public first settlements by the incumbent recipe and a funded road destination.

The additional candidate maximizes the funded third-site value outside the original
shortlist. Every nomination competes under the identical recipe-plus-fallback score.
No real road, return pick, grant order, or spending decision is overridden here.
"""
from dataclasses import replace
from time import perf_counter

import numpy as np

from colonist_rl.contracts import Action, Building, RESOURCES, VisibleEvent
from colonist_rl.planner.opening_position_value import (
    _COSTS, _PIPS, _ROLLS, opening_slate, setup_stage,
)
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy

DRAWS = 32
SNAKE = (0, 1, 2, 3, 3, 2, 1, 0)
EXPANSION = _COSTS[0] + _COSTS[1]
FOLLOWUP = np.array([_COSTS[3], EXPANSION, _COSTS[2]])
# Independent deterministic draft perturbations and joint production paths.
_DRAFT_NOISE = np.random.default_rng(198812031).gumbel(size=(8, DRAWS, 54))
_ROLL_PATHS = np.random.default_rng(198812032).integers(1, 7, size=(2, DRAWS, 24)).sum(axis=0)


def _quality(pips):
    rates = np.divide(
        pips[..., None, :], _COSTS, where=_COSTS > 0,
        out=np.full((*pips.shape[:-1], *_COSTS.shape), np.inf),
    ).min(axis=-1)
    return pips.sum(axis=-1) + rates @ (1.0, 1.0, 1.7, 2.0) + 1.2 * (pips > 0).sum(axis=-1)


def _buy_expansion(hands, ratios):
    """Pay the full expansion price, making cheapest legal trades for missing cards."""
    remainder = np.maximum(hands - EXPANSION, 0)
    missing = np.maximum(EXPANSION - hands, 0).sum(axis=-1)
    # On tied exchange rates, resource order makes the residual hand deterministic.
    for resource in np.argsort(ratios, kind="stable"):
        trades = np.minimum(missing, remainder[:, resource] // ratios[resource])
        remainder[:, resource] -= trades * ratios[resource]
        missing -= trades
    return missing == 0, remainder


def _can_pay(hands, ratios):
    """All three following build recipes from the same hand and public port rates."""
    surplus = np.maximum(hands[:, None, :] - FOLLOWUP, 0)
    deficits = np.maximum(FOLLOWUP - hands[:, None, :], 0).sum(axis=-1)
    return (surplus // ratios).sum(axis=-1) >= deficits


def first_road_view(view, first):
    """Public setup transition after a proposed first settlement on a standard board."""
    player = view.player_id
    occupied = {r.edge for r in view.roads}
    edges = [
        Action("BUILD_ROAD", i) for i, edge in enumerate(view.board.edges)
        if first in edge and i not in occupied
    ]
    players = tuple(
        replace(p, settlements_left=p.settlements_left-1, victory_points=p.victory_points+1)
        if p.player_id == player else p for p in view.players
    )
    version = view.context.version + 1
    return replace(
        view,
        context=replace(view.context, kind="BUILD_INITIAL_ROAD", version=version),
        players=players,
        buildings=tuple(sorted((*view.buildings, Building(first, player)), key=lambda b: b.vertex)),
        events=(*view.events, VisibleEvent(version, "BUILD_SETTLEMENT", player))[-64:],
        legal_actions=tuple(sorted(edges, key=repr)),
    )


class _Forecast:
    def __init__(self, view):
        self.view = view
        self.seat = view.player_id
        n = len(view.board.vertices)
        adjacency = np.zeros((n, n), dtype=bool)
        self.outgoing = [[] for _ in range(n)]
        for edge, (a,b) in enumerate(view.board.edges):
            adjacency[a, b] = adjacency[b, a] = True
            self.outgoing[a].append((b, edge))
            self.outgoing[b].append((a, edge))
        self.excludes = adjacency | np.eye(n, dtype=bool)
        self.distance_two = (adjacency @ adjacency) & ~self.excludes
        self.occupied_edges = {r.edge for r in view.roads}
        self.legal = np.zeros(n, dtype=bool)
        self.legal[[a.target for a in view.legal_actions]] = True

        production = np.zeros((n, 13, len(RESOURCES)), dtype=np.int16)
        for tile, vertices in zip(view.board.tiles, view.board.tile_vertices, strict=True):
            if tile.number:
                production[list(vertices), tile.number, RESOURCES.index(tile.resource)] += 1
        self.pips = np.einsum("vnr,n->vr", production, _PIPS)
        self.total_pips = self.pips.sum(axis=-1)
        self.single_quality = _quality(self.pips)
        self.pair_pips = self.pips[:, None] + self.pips
        self.pair_quality = _quality(self.pair_pips)
        self.grant = production.sum(axis=1)
        self.ratios = np.full((n, len(RESOURCES)), 4)
        self.ports = {}
        for port in view.board.ports:
            cols = slice(None) if port.resource is None else RESOURCES.index(port.resource)
            self.ratios[list(port.vertices), cols] = port.ratio
            for vertex in port.vertices:
                self.ports[vertex] = port.resource or "ANY"

        # Marginal draws for the first 8 rolls reproduce the ordinary return recipe.
        self.recipe_income = production[:, _ROLLS[:, :8]].sum(axis=2)
        self.early_income = production[:, _ROLL_PATHS[:, :16]].sum(axis=2)
        self.late_income = production[:, _ROLL_PATHS[:, 16:]].sum(axis=2)
        self.grant = self.grant + view.hand
        self.raw = PublicTurnPlannerPolicy()
        self.first_sites = {b.owner: b.vertex for b in view.buildings}
        # The backend presents standard setup actions in repr-sorted legal-menu order.
        self.menu_order = [a.target for a in view.legal_actions]

    def _return_scores(self, first):
        ratios = np.minimum(self.ratios[first], self.ratios)
        port_production = (self.pair_pips[first] * (1 / ratios - 1 / 4)).sum(axis=1)
        hands = self.recipe_income[first] + self.recipe_income + self.grant[:, None]
        access = (hands[:, :, None] >= _COSTS).all(axis=-1).mean(axis=1)
        return self.pair_quality[first] + 2.2 * port_production + 2.0 * access.sum(axis=1)

    def draft(self, first):
        available = np.broadcast_to(self.legal & ~self.excludes[first], (DRAWS, len(self.legal))).copy()
        starts = {**self.first_sites, self.seat: first}
        scores = self._return_scores(first)
        for step in range(self.seat + 1, len(SNAKE)):
            actor = SNAKE[step]
            if actor == self.seat:
                frontier = np.where(self.distance_two & available[:, None, :],
                                    self.total_pips, 0).max(axis=-1)
                rank = np.where(available, scores + .20 * frontier, -np.inf)
                # Preserve the tie order of the exact live settlement menu.
                indices = np.argmax(rank[:, self.menu_order], axis=-1)
                second = np.asarray(self.menu_order)[indices]
                pick = second
            else:
                quality = self.pair_quality[starts[actor]] if actor in starts else self.single_quality
                rank = _DRAFT_NOISE[step] + quality / 2.5
                pick = np.argmax(np.where(available, rank, -np.inf), axis=1)
                starts[actor] = pick
            available &= ~self.excludes[pick]
        return second, available

    def target_economy(self, first, second, targets):
        starting_ratios = np.minimum(self.ratios[first], self.ratios[second])
        early_hand = self.grant[second] + self.early_income[first] + self.early_income[second]
        funded, remaining = _buy_expansion(early_hand, starting_ratios)
        funding = float(funded.mean())
        late_pair = self.late_income[first] + self.late_income[second]
        result = {}
        for target in targets:
            discount = 0.0
            new_ratios = np.minimum(starting_ratios, self.ratios[target])
            if np.any(new_ratios < starting_ratios):
                hand = remaining + late_pair + self.late_income[target]
                gain = _can_pay(hand, new_ratios) & ~_can_pay(hand, starting_ratios)
                discount = float((funded & gain.any(axis=1)).mean())
            value = (2 + .20 * self.total_pips[target]) * funding + 3 * discount
            result[target] = (float(value), funding, discount)
        return result

    def evaluate(self, option):
        first = option.action.target
        # No opponent moves between this hypothetical settlement and its real road.
        road = self.raw.act(first_road_view(self.view, first)).target
        a,b = self.view.board.edges[road]
        middle = b if a == first else a
        targets = sorted(
            v for v,e in self.outgoing[middle]
            if e not in self.occupied_edges and self.legal[v] and self.distance_two[first, v]
        )
        seconds, legal_at_end = self.draft(first)
        # A later setup road could only take the extension by attaching to a
        # settlement at middle/target, which would already exclude the target.
        values = np.zeros((DRAWS, len(targets)))
        funds = np.zeros_like(values)
        discounts = np.zeros_like(values)
        for second in np.unique(seconds):
            subset = seconds == second
            for index, (target, metrics) in enumerate(self.target_economy(first, second, targets).items()):
                alive = subset & legal_at_end[:, target]
                values[alive,index], funds[alive,index], discounts[alive,index] = metrics
        mass = float(values.max(axis=1).mean()) if targets else 0.0
        named = int(np.argmax(values.mean(axis=0))) if targets and mass > 0 else None
        target = targets[named] if named is not None else None
        details = [
            dict(target=v, port=self.ports.get(v), third_pips=int(self.total_pips[v]),
                 survival=float(legal_at_end[:,v].mean()), funded_and_survives=float(funds[:,j].mean()),
                 newly_affordable_via_port=float(discounts[:,j].mean()), value=float(values[:,j].mean()))
            for j,v in enumerate(targets)
        ]
        return {
            "site": first, "road": road, "target": target,
            "recipe": option.recipe_score, "fallback_value": mass, "score": option.recipe_score + mass,
            "target_port": self.ports.get(target), "targets": details,
            "mean_return_pips": float(self.total_pips[seconds].mean()),
            "return_counts": {str(v): int(n) for v,n in zip(*np.unique(seconds, return_counts=True))},
        }


def evaluate_root(view, incumbent):
    """Return the four first-pick policies on this exact legal public root."""
    if setup_stage(view) != 1 or view.player_id != len(view.buildings):
        raise ValueError("the study requires a standard first settlement in snake order")
    clock = perf_counter()
    pool = opening_slate(view, incumbent, include_remaining=True)
    ordered_ms = 1000 * (perf_counter() - clock)
    slate = [x.action.target for x in pool[:4]]
    remainder = [x.action.target for x in pool[4:]]
    clock = perf_counter()
    forecast = _Forecast(view)
    prep_ms = 1000 * (perf_counter()-clock)
    candidates, cost = {}, {}
    for option in pool:
        clock = perf_counter()
        first = option.action.target
        candidates[str(first)] = forecast.evaluate(option)
        cost[first] = 1000 * (perf_counter()-clock)
    details = lambda vertex: candidates[str(vertex)]
    # Remainder order already favors higher recipe scores then stable legal-menu order.
    ordinary = remainder[0] if remainder else None
    fallback = max(remainder, key=lambda v: details(v)["fallback_value"]) if remainder else None

    arms, times = {}, {}
    arms["recipe"] = max(slate, key=lambda v: details(v)["recipe"])
    times["recipe"] = ordered_ms
    for name, extra in [("slate4", None), ("recipe5", ordinary), ("fallback5", fallback)]:
        ids = slate + ([extra] if extra is not None else [])
        # Stable max prefers a retained site when the extra only ties its score.
        arms[name] = max(ids, key=lambda v: details(v)["score"])
        measured = sum(cost.values()) if name == "fallback5" else sum(cost[v] for v in ids)
        times[name] = ordered_ms + prep_ms + measured
    return {
        "arms": arms, "slate4": slate, "recipe_extra": ordinary, "fallback_extra": fallback,
        "candidates": candidates, "arm_ms": times,
        "timing_parts_ms": {"recipe_menu":ordered_ms, "forecast_prep":prep_ms,
                            "all_candidate_forecasts":sum(cost.values())},
    }
