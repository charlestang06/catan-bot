"""Score the state reached by a named two-point plan using a bounded race to ten."""

import importlib.util
import sys
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, Building, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.settlement_sites import (
    connectable_road_edges,
    connected_settlement_sites,
    settlement_exclusion,
)

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "v8-strategic-continuations/midgame/candidate.py"
spec = importlib.util.spec_from_file_location("historical_two_point", OLD)
history = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = history
spec.loader.exec_module(history)
CITY, SETTLE, ROAD, KNIGHT = history.CITY, history.SETTLE, history.ROAD, history.KNIGHT
COST = {k: np.array(PUBLIC_BUILD_COSTS[k]) for k in (CITY, SETTLE, ROAD)}
CLOCK = np.arange(25)[:, None]


@dataclass(frozen=True)
class Position:
    score: int
    time: int
    hand: tuple
    buildings: tuple
    roads: tuple
    road_award: bool
    army: bool


class Continuation:
    """A deterministic expected-income approximation using only the acting view."""

    def __init__(self, view, options):
        self.view = view
        self.own, rivals = history.geometry(view)
        self.seat = view.player_id
        self.layout = view.board
        self.board = board_production(self.layout)
        self.required = max(5, max(p.longest_road for p in rivals) + 1)
        self.base_villages = sum(b.owner == self.seat and b.level == 1 for b in view.buildings)
        self.base_cities = sum(b.owner == self.seat and b.level == 2 for b in view.buildings)
        self.start = Position(
            view.own_victory_points,
            0,
            tuple(view.hand),
            view.buildings,
            view.roads,
            self.own.has_longest_road,
            self.own.has_largest_army,
        )
        self.knight = any(route.category == "army" for route in options)
        self.awards = sorted({p.steps for p in options if p.category == "road_award"})
        self.rival_extension = max((self.single_road_length(p) for p in rivals), default=0)
        tile = self.layout.tiles[view.robber_tile]
        self.site_rate = self.board.pips.astype(float) / 9.0  # four rolls per own turn
        if tile.number:
            idx = RESOURCES.index(tile.resource)
            self.site_rate[list(self.layout.tile_vertices[view.robber_tile]), idx] -= (
                6 - abs(7 - tile.number)
            ) / 9.0

        # The caches live for this root only.
        self.economy = lru_cache(maxsize=None)(self.economy)
        self.next_steps = lru_cache(maxsize=None)(self.next_steps)
        self.trail = lru_cache(maxsize=None)(self.trail)

    def single_road_length(self, rival):
        current = rival.longest_road
        if not rival.roads_left or current < 4:
            return current
        ids = [r.edge for r in self.view.roads if r.owner == rival.player_id]
        blocks = tuple(sorted(b.vertex for b in self.view.buildings if b.owner != rival.player_id))
        return max(
            (
                _trail(self.layout, tuple(sorted((*ids, e))), blocks)
                for e in connectable_road_edges(
                    self.layout, self.view.buildings, self.view.roads, rival.player_id
                )
            ),
            default=current,
        )

    def trail(self, buildings, roads):
        return _trail(
            self.layout,
            tuple(sorted(r.edge for r in roads if r.owner == self.seat)),
            tuple(sorted(b.vertex for b in buildings if b.owner != self.seat)),
        )

    def economy(self, buildings):
        mine = [b for b in buildings if b.owner == self.seat]
        rate = sum((b.level * self.site_rate[b.vertex] for b in mine), start=np.zeros(5))
        ratios = maritime_ratios(self.board.ports, (b.vertex for b in mine))
        return rate, ratios

    def pay(self, state, kind):
        rate, ratios = self.economy(state.buildings)
        balance = np.asarray(state.hand) + CLOCK[: 25 - state.time] * rate - COST[kind]
        rounded = np.floor(balance + 1e-8).astype(int)
        missing = np.maximum(-rounded, 0).sum(axis=1)
        possible = np.flatnonzero((np.maximum(rounded, 0) // ratios).sum(axis=1) >= missing)
        if not len(possible):
            return None
        t = int(possible[0])
        paid = balance[t].copy()
        for i in np.flatnonzero(rounded[t] < 0):
            for _ in range(-rounded[t, i]):
                donors = np.flatnonzero(paid + 1e-8 >= ratios)
                donor = min(donors, key=lambda d: (ratios[d], d in (3, 4), -paid[d], d))
                paid[donor] -= ratios[donor]
                paid[i] += 1
        assert min(paid) > -1e-7
        return replace(state, time=state.time + t, hand=tuple(np.maximum(paid, 0)))

    def project(self, state, steps):
        for kind, target in steps:
            if kind == KNIGHT:
                if state.army or not self.knight:
                    return None
                state = replace(state, score=state.score + 2, army=True)
                continue
            state = self.pay(state, kind)
            if state is None:
                return None
            if kind == CITY:
                assert any(
                    b.owner == self.seat and b.vertex == target and b.level == 1
                    for b in state.buildings
                )
                buildings = tuple(
                    replace(b, level=2) if b.vertex == target else b for b in state.buildings
                )
                state = replace(state, buildings=buildings, score=state.score + 1)
            elif kind == SETTLE:
                state = replace(
                    state,
                    buildings=(*state.buildings, Building(target, self.seat)),
                    score=state.score + 1,
                )
            else:
                roads = (*state.roads, Road(target, self.seat))
                claim = not state.road_award and self.trail(state.buildings, roads) >= self.required
                state = replace(
                    state,
                    roads=roads,
                    score=state.score + 2 * int(claim),
                    road_award=state.road_award or claim,
                )
        return state

    def next_steps(self, buildings, roads, road_award, army):
        villages = [b.vertex for b in buildings if b.owner == self.seat and b.level == 1]
        cities = sum(b.owner == self.seat and b.level == 2 for b in buildings)
        roads_left = self.own.roads_left - (len(roads) - len(self.start.roads))
        options = []
        rank = lambda v: (-self.site_rate[v].sum(), v)
        if self.own.cities_left + self.base_cities > cities:
            options.extend(((CITY, v),) for v in sorted(villages, key=rank)[:2])
        connect = set(connectable_road_edges(self.layout, buildings, roads, self.seat))
        if self.own.settlements_left + self.base_villages > len(villages):
            direct = set(connected_settlement_sites(self.layout, buildings, roads, self.seat))
            options.extend(((SETTLE, v),) for v in sorted(direct, key=rank)[:2])
            if roads_left:
                excluded = settlement_exclusion(self.layout, buildings) | direct
                access = {}
                for e in sorted(connect):
                    for v in self.layout.edges[e]:
                        if v not in excluded:
                            access.setdefault(v, e)
                options.extend(
                    ((ROAD, access[v]), (SETTLE, v)) for v in sorted(access, key=rank)[:2]
                )
        if self.knight and not army:
            options.append(((KNIGHT, None),))
        if not road_award and roads_left:
            used = {r.edge for r in roads if r.owner == self.seat}
            # Reconsider a legal award route from the original menu after an economic build.
            candidates = {
                tuple((kind, edge) for kind, edge in path if edge not in used)
                for path in self.awards
            }
            todo = [
                path
                for path in candidates
                if path and len(path) <= roads_left and path[0][1] in connect
            ]
            options.extend(sorted(todo, key=lambda x: (len(x), x))[:2])
        return options

    def fragility(self, state):
        if (
            state.road_award
            and not self.start.road_award
            and self.rival_extension > self.trail(state.buildings, state.roads)
        ):
            return 1.5
        return 0.0

    def estimate(self, route):
        endpoint = self.project(self.start, route.steps)
        if not endpoint:
            return 32.0, {"funded": False}
        best = None
        beam = [(endpoint, ())]
        for _ in range(5):
            next_states = []
            for state, steps in beam:
                if state.score >= 10:
                    finish = state.time + self.fragility(state)
                    if best is None or finish < best[0]:
                        best = (finish, steps)
                    continue
                if best is not None and state.time >= best[0]:
                    continue
                for path in self.next_steps(
                    state.buildings, state.roads, state.road_award, state.army
                ):
                    after = self.project(state, path)
                    if after is not None and after.score > state.score:
                        next_states.append((after, (*steps, *path)))

            def priority(pair):
                state = pair[0]
                rate, _ = self.economy(state.buildings)
                return (
                    state.time
                    + self.fragility(state)
                    + max(0, 10 - state.score) * 4.5 / max(0.25, rate.sum()),
                    -state.score,
                    -sum(state.hand),
                )

            beam = sorted(next_states, key=priority)[:3]
        tail = best[0] - endpoint.time if best else 28 - endpoint.time
        # An unfinished route cannot benefit from starting later at the cutoff.
        score = route.score + tail if best else 28.0 + 0.25 * route.score
        return float(score), {
            "funded": True,
            "two_time": endpoint.time,
            "estimated_finish": None if best is None else best[0],
            "tail": None if best is None else tail,
            "income": float(self.economy(endpoint.buildings)[0].sum()),
            "ratios": self.economy(endpoint.buildings)[1].tolist(),
            "points": endpoint.score,
            "continuation": () if best is None else best[1],
        }


class TerminalRoute(history.Midgame):
    def __init__(self):
        super().__init__(True)
        self.opportunities = []

    def act(self, view):
        stock = PlannerPolicy.act(self, view)
        ctx = view.context
        if (
            ctx.kind != "PLAY_TURN"
            or ctx.turn_owner != view.player_id
            or not ctx.has_rolled
            or ctx.free_roads
            or ctx.offer
            or self._finisher.certified_action is stock
            or immediate_win_action(view) is stock
        ):
            return stock
        own, rivals = history.geometry(view)
        peak = max(p.victory_points for p in rivals)
        if self.root is not None:
            return self.continue_route(view, stock, own, rivals, peak) if self.pending else stock
        if stock.kind not in history.TYPES or not 4 <= view.own_victory_points <= 6 or peak > 8:
            return stock
        key = (stock.kind, stock.target)
        options = history.routes(view)
        baseline = [p for p in options if p.steps[0] == key]
        families = sorted({p.category for p in options})
        if len(families) < 2 or not baseline:
            return stock
        self.stats["opportunities"] += 1
        rank = lambda p: (p.score, p.steps[0] != key, -p.pips, p.steps)
        short = set(sorted(baseline, key=rank)[:2])
        for family in families:
            short.update(sorted((p for p in options if p.category == family), key=rank)[:3])
        model = Continuation(view, options)
        estimates = {p: model.estimate(p) for p in sorted(short, key=rank)}
        choose = lambda p: (estimates[p][0], p.steps[0] != key, *rank(p))
        best = min(short, key=choose)
        prior = min((p for p in short if p.steps[0] == key), key=choose)
        fastest = min(options, key=rank)
        fastest_prior = min(baseline, key=rank)
        fast_changes = fastest_prior.score - fastest.score >= 0.75
        details = {
            "version": ctx.version,
            "turn": ctx.turn_number,
            "own": view.own_victory_points,
            "peak": peak,
            "stock": key,
            "stock_route": prior.category,
            "stock_steps": prior.steps,
            "selected": best.steps[0],
            "route": best.category,
            "steps": best.steps,
            "before": estimates[prior][0],
            "after": estimates[best][0],
            "stock_projection": estimates[prior][1],
            "selected_projection": estimates[best][1],
            "fastest": fastest.steps[0] if fast_changes else key,
            "fastest_route": fastest.category if fast_changes else fastest_prior.category,
            "fastest_changes": fast_changes,
        }
        if not self.opportunities or fast_changes or best.steps[0] != key:
            self.opportunities.append(details)
        if estimates[prior][0] - estimates[best][0] < 0.75 or best.steps[0] == key:
            return stock
        self.root = details
        self.stats["fired"] = 1
        self.decisions.append(details)
        self.pending = best.steps[1:]
        return next(a for a in view.legal_actions if (a.kind, a.target) == best.steps[0])
