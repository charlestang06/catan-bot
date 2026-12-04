"""Compare paid city, settlement and award routes competing for the current hand."""

import runpy
from collections import Counter
from functools import cache
from pathlib import Path

from colonist_rl.board import RulesConfig
from colonist_rl.contracts import Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import PlannedStep, _context_supported, _PublicContract
from colonist_rl.planner.race_to_ten import (
    _CITY_COST,
    _DICE_PATHS,
    _EXPANSION_COST,
    _ROAD_COST,
    _SETTLEMENT_COST,
    _as_intention,
    _as_step,
    _PublicRace,
)
from colonist_rl.planner.road_award_defense import _trail
from colonist_rl.settlement_sites import connectable_road_edges, settlement_exclusion

HERE = Path(__file__).resolve().parent
PROOFS = runpy.run_path(str(HERE.parents[1] / "v8-routes-to-ten/finish/cards.py"))
CITY, ROAD, SITE, TRADE = "BUILD_CITY", "BUILD_ROAD", "BUILD_SETTLEMENT", "MARITIME_TRADE"
STANDARD = RulesConfig.standard()
ALLOWED = {CITY, ROAD, SITE, TRADE}


def compact(s):
    return (
        [s.kind, s.target, list(s.give), list(s.receive)] if s.kind == TRADE else [s.kind, s.target]
    )


def route_family(route):
    builds = [s.kind for s in route if s.kind != TRADE]
    if not builds:
        return None
    if builds[0] == ROAD and len(builds) > 1 and builds[1] == SITE:
        return "road_settlement"
    return {CITY: "city", SITE: "settlement", ROAD: "award_road"}[builds[0]]


class Purchases:
    def __init__(self, view):
        self.race = race = _PublicRace(view)
        race.initial = PROOFS["public_bank"](view, race.initial, view.legal_actions)
        self.risk = cache(self.risk)
        self.estimate = cache(self.estimate)

    def risk(self, buildings, roads, holder):
        """One credible rival road can take two points from a current holder."""
        race = self.race
        if holder != race.actor:
            return 0.0
        board = race.view.board
        own = tuple(sorted(r.edge for r in roads if r.owner == race.actor))
        blocks = tuple(sorted(b.vertex for b in buildings if b.owner != race.actor))
        length = _trail(board, own, blocks)
        exposure = 0.0
        for rival in race.rivals:
            if rival.resource_count < 2 or not rival.roads_left:
                continue
            rid = rival.player_id
            owned = tuple(r.edge for r in roads if r.owner == rid)
            if len(owned) + 1 <= length:
                continue
            blocks = tuple(sorted(b.vertex for b in buildings if b.owner != rid))
            if any(
                _trail(board, tuple(sorted((*owned, e))), blocks) > length
                for e in connectable_road_edges(board, buildings, roads, rid)
            ):
                exposure = max(exposure, min(rival.resource_count / 6, 1.0))
        return exposure

    def choices(self, remembered):
        race = self.race
        initial = race.initial
        shape = race._geometry(initial.buildings, initial.roads)
        public_menu = set(race.view.legal_actions)
        ratios = race._ratios(initial.buildings)
        by_family = {}

        def add(family, steps, funding):
            if funding is None:
                return
            path = (*funding, *steps)
            if _as_intention(path[0]) not in public_menu:
                return
            result = race._play(initial, race.holder, path)
            if result is None:
                return
            state, holder = result
            quality = (
                race.vertex_pips[steps[-1].target] + 32 * race._port_gain(steps[-1].target, ratios)
                if steps[-1].kind != ROAD
                else 0
            )
            by_family.setdefault(family, []).append((quality, path, state, holder))

        if initial.cities_left:
            funding = race._fund(initial, _CITY_COST)
            for vertex in shape.cities:
                add("city", (PlannedStep(CITY, vertex),), funding)
        if initial.settlements_left:
            funding = race._fund(initial, _SETTLEMENT_COST)
            for vertex in shape.sites:
                add("settlement", (PlannedStep(SITE, vertex),), funding)
        if initial.settlements_left and initial.roads_left:
            funding = race._fund(initial, _EXPANSION_COST)
            if funding is not None:
                used = settlement_exclusion(race.view.board, initial.buildings) | set(shape.sites)
                for edge in shape.edges:
                    for vertex in race.view.board.edges[edge]:
                        if vertex not in used:
                            add(
                                "road_settlement",
                                (PlannedStep(ROAD, edge), PlannedStep(SITE, vertex)),
                                funding,
                            )
        if initial.roads_left:
            funding = race._fund(initial, _ROAD_COST)
            if funding is not None:
                prior = self.risk(initial.buildings, initial.roads, race.holder)
                if race.holder != race.actor or prior:
                    for edge in shape.edges:
                        roads = tuple(
                            sorted((*initial.roads, Road(edge, race.actor)), key=lambda r: r.edge)
                        )
                        holder = race._road_holder(initial.buildings, roads, race.holder)
                        if holder == race.actor and (
                            race.holder != holder
                            or self.risk(initial.buildings, roads, holder) < prior
                        ):
                            add("award_road", (PlannedStep(ROAD, edge),), funding)
        choices = []
        for family, items in by_family.items():
            ordered = sorted(items, key=lambda p: -p[0])
            keep = ordered if family == "award_road" else ordered[:2]
            if family == "road_settlement" and remembered is not None:
                keep += [p for p in ordered[2:] if p[1][-1].target == remembered]
            choices.extend((family, *option[1:]) for option in keep)
        return choices

    def estimate(self, state, holder):
        race = self.race
        now, leader, _ = race._turn(state, holder, frozenset())
        points = race.points(now, leader)
        danger = self.risk(now.buildings, now.roads, leader)
        projected = race._forecast_bank(now)
        future = [0.0, 0.0]
        wins = [0.0, 0.0]
        paths = _DICE_PATHS[:12]
        for dice in paths:
            branch, branch_holder, score = projected, leader, points
            for i, rolls in enumerate(dice[:2]):
                if score < race.target:
                    branch = race._roll(branch, rolls)
                    closed = race.contested if i == 1 else frozenset()
                    branch, branch_holder, _ = race._turn(branch, branch_holder, closed)
                    score = race.points(branch, branch_holder)
                future[i] += score / len(paths)
                wins[i] += int(score >= race.target) / len(paths)
        income = sum(
            b.level * sum((6 - abs(7 - n)) / 36 for n, _ in race.yields[b.vertex])
            for b in now.buildings
            if b.owner == race.actor
        )
        value = (
            points
            + 0.7 * (future[0] - points)
            + 0.45 * (future[1] - future[0])
            + 2 * wins[0]
            + wins[1]
            + 0.55 * income
            - 1.25 * danger
        )
        return {
            "value": round(value, 6),
            "points_this_turn": points,
            "hand_after_turn": list(now.hand),
            "points_next_two_turns": [round(x, 5) for x in future],
            "winning_fraction": [round(x, 4) for x in wins],
            "income_per_roll": round(income, 5),
            "one_road_exposure": round(danger, 5),
        }

    def compare(self, view, stock, parent, remembered):
        race = self.race
        options = self.choices(remembered)
        if len({o[0] for o in options}) < 2:
            return None
        start = _as_step(stock)
        pending = (
            parent._economy._remaining
            if (
                parent._economy.committed_action is stock
                and parent._economy._route_turn == view.context.turn_number
            )
            else ()
        )
        baseline_steps = (start, *map(_as_step, pending))
        projected = race._play(race.initial, race.holder, baseline_steps)
        if projected is None:
            return None
        state, owner = projected
        rest, rest_owner, suffix = race._turn(state, owner, frozenset())
        family = route_family((*baseline_steps, *suffix))
        if family is None or race.points(rest, rest_owner) >= race.target:
            return None
        first_build = next(step for step in (*baseline_steps, *suffix) if step.kind != TRADE)
        if family == "award_road" and not any(
            name == "award_road" and path[-1] == first_build for name, path, *_ in options
        ):
            return None
        original = self.estimate(state, owner)
        quotes = []
        best = None
        delta = 0.0
        for other_family, path, other, other_owner in options:
            quote = self.estimate(other, other_owner)
            entry = {"family": other_family, "route": [compact(x) for x in path], **quote}
            quotes.append(entry)
            if (
                other_family == family
                or _as_intention(path[0]) == stock
                or quote["points_this_turn"] < original["points_this_turn"]
            ):
                continue
            improvement = quote["value"] - original["value"]
            if improvement > delta:
                delta, best = improvement, (path, entry)
        details = {
            "turn": view.context.turn_number,
            "version": view.context.version,
            "hand": list(view.hand),
            "own_points": view.own_victory_points,
            "remembered": remembered,
            "stock": compact(start),
            "stock_family": family,
            "stock_projected_steps": [compact(x) for x in (*baseline_steps, *suffix)],
            "stock_estimate": original,
            "offers": quotes,
            "margin": round(delta, 6),
        }
        if best and delta >= 0.25:
            details["selected"] = best[1]
            return best[0], details
        return (), details


class PurchaseChoice:
    def __init__(self, passive=False):
        self.passive = passive
        self.root = None
        self.samples = []
        self.pending = ()
        self.delivered = []
        self.interrupted = None
        self.counts = Counter()

    def choose(self, view, stock, parent):
        if self.pending:
            if view.context.turn_number != self.root["turn"]:
                self.interrupted, self.pending = "turn_ended", ()
            elif _context_supported(view):
                step = self.pending[0]
                match = next((a for a in view.legal_actions if a == _as_intention(step)), None)
                protected = PROOFS["already_winning"](view, stock, parent._finisher)
                if match is None or (protected and match != stock):
                    self.interrupted, self.pending = "unavailable_or_win", ()
                else:
                    self.pending = self.pending[1:]
                    self.delivered.append([view.context.version, compact(step)])
                    parent._economy._remaining = ()
                    return match
        if (
            self.root
            or stock.kind not in ALLOWED
            or not _context_supported(view)
            or view.rules != STANDARD
        ):
            return stock
        if (
            not 4 <= view.own_victory_points <= 8
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) >= 9
            or sum(view.hand) < 4
        ):
            return stock
        self.counts["paid_menus"] += 1
        if PROOFS["already_winning"](view, stock, parent._finisher):
            self.counts["protected_finish"] += 1
            return stock
        try:
            choice = Purchases(view).compare(view, stock, parent, parent.destination_plan.target)
        except _PublicContract:
            self.counts["incomplete_public_information"] += 1
            return stock
        if choice is None:
            return stock
        path, details = choice
        self.counts["comparisons"] += 1
        self.samples.append(details)
        if not path:
            return stock
        self.root = details
        if self.passive:
            return stock
        self.pending = tuple(path[1:])
        self.delivered.append([view.context.version, compact(path[0])])
        parent._economy._remaining = ()
        return next(a for a in view.legal_actions if a == _as_intention(path[0]))


class PurchaseActor(PlannerPolicy):
    def __init__(self, passive=False):
        super().__init__()
        self.choice = PurchaseChoice(passive)
        self.stats = Counter()
        self.decisions = []

    def act(self, view):
        move = self.choice.choose(view, super().act(view), self)
        if self.choice.root and not self.choice.passive and not self.decisions:
            self.decisions.append(self.choice.root)
            self.stats["fired"] += 1
        return move
