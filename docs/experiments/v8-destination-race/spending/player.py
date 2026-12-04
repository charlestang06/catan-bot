"""Choose which funded settlement to buy before an opponent can close it."""

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import RESOURCES, Action
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.funding import _after_spending
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported, _PublicContract
from colonist_rl.planner.race_to_ten import (
    _EXPANSION_COST,
    _SETTLEMENT_COST,
    _as_intention,
    _as_step,
    _PublicRace,
    _trail_length,
)
from colonist_rl.settlement_sites import settlement_exclusion, settlement_site_distances

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE.parent / "forecast"),
    str(HERE.parents[1] / "v8-road-continuations/purchases"),
]
from chooser import CITY, PROOFS, ROAD, SITE, TRADE, compact
from race import predict

PASS = Action("END_TURN")
BUY = "BUY_DEVELOPMENT_CARD"


def pip_value(race, state):
    production = sum(
        b.level * sum(6 - abs(7 - n) for n, _ in race.yields[b.vertex])
        for b in state.buildings
        if b.owner == race.actor
    )
    return production + 2 * sum(4 - ratio for ratio in race._ratios(state.buildings))


def at_pass(race, state, holder, buying_card):
    view = race.view
    players = []
    for p in view.players:
        edges = tuple(view.board.edges[r.edge] for r in state.roads if r.owner == p.player_id)
        blockers = frozenset(b.vertex for b in state.buildings if b.owner != p.player_id)
        awards = 2 * (int(holder == p.player_id) - int(race.holder == p.player_id))
        common = {
            "has_longest_road": holder == p.player_id,
            "longest_road": _trail_length(edges, blockers),
            "victory_points": p.victory_points + awards,
        }
        if p.player_id == race.actor:
            common.update(
                resource_count=sum(state.hand),
                roads_left=state.roads_left,
                cities_left=state.cities_left,
                settlements_left=state.settlements_left,
                victory_points=p.victory_points + awards + state.building_point_gain,
                development_count=p.development_count + int(buying_card),
            )
        players.append(replace(p, **common))
    # The root financial forecast sees the cost of a newly bought development
    # card and its public count, without assigning the unknown face to this hand.
    beliefs = tuple(
        replace(
            b,
            expected=tuple(map(float, state.hand)),
            lower=state.hand,
            upper=state.hand,
            variance=(0.0,) * len(RESOURCES),
            exact=True,
        )
        if b.player_id == race.actor
        else b
        for b in view.beliefs
    )
    return replace(
        view,
        buildings=state.buildings,
        roads=state.roads,
        hand=state.hand,
        players=tuple(players),
        beliefs=beliefs,
        legal_actions=(PASS,),
        bank=state.bank_lower if state.bank_lower == state.bank_upper else None,
    )


def quote(view, site):
    prediction = predict(view, site)
    return {
        key: prediction[key]
        for key in (
            "exact",
            "adjacent",
            "open",
            "own_exact",
            "own_adjacent",
            "rival_exact",
            "rival_adjacent",
            "rival_first",
        )
    }


def can_still_settle(race, position, site):
    if not position.settlements_left:
        return False
    shape = race._geometry(position.buildings, position.roads)
    if site in shape.sites:
        return race._fund(position, _SETTLEMENT_COST) is not None
    return (
        position.roads_left > 0
        and any(site in race.view.board.edges[edge] for edge in shape.edges)
        and race._fund(position, _EXPANSION_COST) is not None
    )


class Spending(PlannerPolicy):
    def __init__(self, passive=False):
        super().__init__()
        self.passive = passive
        self.root = None
        self.offers = []
        self.counts = Counter()
        self.stats = Counter()
        self.decisions = []
        self.pending = ()
        self.delivered = []
        self.interrupted = None

    def choose(self, view, stock):
        if self.pending:
            if view.context.turn_number != self.root["turn"]:
                self.pending = ()
                self.interrupted = "turn_ended"
            elif _context_supported(view):
                action = next(
                    (a for a in view.legal_actions if a == _as_intention(self.pending[0])), None
                )
                if action is None or (
                    action != stock and PROOFS["already_winning"](view, stock, self._finisher)
                ):
                    self.interrupted, self.pending = "unavailable_or_winning_stock", ()
                else:
                    self.delivered.append([view.context.version, compact(self.pending[0])])
                    self.pending = self.pending[1:]
                    self._economy._remaining = ()
                    return action
        if (
            self.root
            or not _context_supported(view)
            or view.rules != RulesConfig.standard()
            or not 3 <= view.own_victory_points <= 7
            or sum(view.hand) < 4
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) >= 9
            or stock.kind not in {CITY, ROAD, SITE, TRADE, BUY, "END_TURN"}
        ):
            return stock
        self.counts["spending_menus"] += 1
        me = next(p for p in view.players if p.player_id == view.player_id)
        if not me.settlements_left or (
            stock.kind == BUY and me.played_knights >= 2 and not me.has_largest_army
        ):
            return stock
        try:
            evaluated = self.compare(view, stock)
        except _PublicContract:
            self.counts["unsupported_projection"] += 1
            return stock
        if evaluated is None:
            return stock
        details, steps = evaluated
        self.offers.append(details)
        if not steps:
            return stock
        if PROOFS["already_winning"](view, stock, self._finisher):
            details["preserved_finish"] = True
            return stock
        self.root = details
        if self.passive:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(details)
        self.pending = steps[1:]
        self._economy._remaining = ()
        self.delivered.append([view.context.version, compact(steps[0])])
        return next(a for a in view.legal_actions if a == _as_intention(steps[0]))

    def compare(self, view, stock):
        race = _PublicRace(view)
        race.initial = PROOFS["public_bank"](view, race.initial, view.legal_actions)
        excluded = settlement_exclusion(view.board, view.buildings)
        threat = {
            site
            for p in race.rivals
            for site in settlement_site_distances(view, p.player_id, excluded)
        }
        if not threat:
            return None
        shape = race._geometry(race.initial.buildings, race.initial.roads)
        possible = set(shape.sites)
        if race.initial.roads_left:
            possible.update(
                v for e in shape.edges for v in view.board.edges[e] if v not in excluded
            )
        if not possible:
            return None
        adjacent = {v: {v} for v in possible}
        for a, b in view.board.edges:
            if a in adjacent:
                adjacent[a].add(b)
            if b in adjacent:
                adjacent[b].add(a)
        vulnerable = {v for v in possible if threat & adjacent[v]}
        if not vulnerable:
            return None
        root = _after_spending(race, stock)
        if root is None:
            return None
        spent, holder = root
        pending = (
            tuple(_as_step(a) for a in self._economy._remaining)
            if self._economy.committed_action is stock
            and self._economy._route_turn == view.context.turn_number
            else ()
        )
        projected = race._play(spent, holder, pending)
        if projected is None:
            return None
        spent, holder = projected
        if stock == PASS:
            end, owner, suffix = spent, holder, ()
        else:
            end, owner, suffix = race._turn(spent, holder, frozenset())
        ordinary = (_as_step(stock), *pending, *suffix)
        score = race.points(end, owner)
        if score + int(stock.kind == BUY) >= race.target:
            return None
        closed = settlement_exclusion(view.board, end.buildings)
        keep = [
            v for v in vulnerable - closed if stock == PASS or not can_still_settle(race, end, v)
        ]
        if not keep:
            return None
        # Buying two settlements in the stock projection is protected outright.
        stock_sites = [s.target for s in ordinary if s.kind == SITE]
        if len(stock_sites) > 1:
            return None
        stock_site = stock_sites[0] if stock_sites else None
        target = self.destination_plan.target
        # Nominate each exposed exact site before applying the economic shortlist.
        paths = {}
        for site in keep:
            if site in shape.sites:
                route, cost = (PlannedStep(SITE, site),), _SETTLEMENT_COST
            else:
                edge = next((e for e in shape.edges if site in view.board.edges[e]), None)
                if edge is None or not race.initial.roads_left:
                    continue
                route, cost = (PlannedStep(ROAD, edge), PlannedStep(SITE, site)), _EXPANSION_COST
            funding = race._fund(race.initial, cost)
            if funding is None:
                continue
            path = (*funding, *route)
            if _as_intention(path[0]) == stock or _as_intention(path[0]) not in view.legal_actions:
                continue
            position = race._play(race.initial, race.holder, path)
            if position is None:
                continue
            alt, alt_owner, _ = race._turn(*position, frozenset())
            if (
                race.points(alt, alt_owner) < score
                or pip_value(race, alt) < pip_value(race, end) - 3
            ):
                continue
            if (
                stock_site is not None
                and stock_site in settlement_exclusion(view.board, alt.buildings)
                and not any(b.vertex == stock_site and b.owner == race.actor for b in alt.buildings)
            ):
                continue
            paths[site] = (path, alt, alt_owner)
        if not paths:
            return None
        candidates = sorted(
            paths, key=lambda v: (-pip_value(race, paths[v][1]), len(paths[v][0]), v)
        )[:2]
        if target in paths and target not in candidates:
            candidates.append(target)
        await_view = at_pass(race, end, owner, stock.kind == BUY)
        offers = []
        selected = None
        best = -1.0
        for site in candidates:
            path, alt, alt_owner = paths[site]
            danger = quote(await_view, site)
            displaced = None
            if stock_site is not None and stock_site not in settlement_exclusion(
                view.board, alt.buildings
            ):
                displaced = quote(at_pass(race, alt, alt_owner, False), stock_site)
            incumbent_risk = displaced["rival_first"] if displaced else 0.0
            extra = max(
                0,
                sum(s.kind in (ROAD, TRADE) for s in path)
                - sum(s.kind in (ROAD, TRADE) for s in ordinary),
            )
            sacrifice = max(0, pip_value(race, end) - pip_value(race, alt))
            minimum = 0.10 + 0.02 * extra + 0.01 * sacrifice
            margin = danger["rival_first"] - incumbent_risk - minimum
            offers.append(
                {
                    "site": site,
                    "path": [compact(s) for s in path],
                    "deferred_forecast": danger,
                    "stock_site_deferred": displaced,
                    "alternative_points": race.points(alt, alt_owner),
                    "pip_sacrifice": sacrifice,
                    "extra_steps": extra,
                    "required_advantage": minimum,
                    "margin": round(margin, 6),
                }
            )
            if danger["rival_first"] >= 0.15 and margin >= 0 and margin > best:
                best, selected = margin, site
        return (
            {
                "version": view.context.version,
                "turn": view.context.turn_number,
                "own_points": view.own_victory_points,
                "hand": list(view.hand),
                "remembered": target,
                "stock": compact(_as_step(stock)),
                "stock_route": [compact(s) for s in ordinary],
                "stock_site": stock_site,
                "stock_turn_points": score,
                "offers": offers,
                "selected": selected,
            },
            paths[selected][0] if selected is not None else (),
        )

    def act(self, view):
        return self.choose(view, super().act(view))
