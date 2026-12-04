"""Select a legal paid road by the first settlement that can close its destination."""

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from colonist_rl.board import RulesConfig
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_followthrough import _road_options
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.public_turn_planner import _context_supported
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.planner.road_award_defense import _trail

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "forecast"))
sys.path.insert(0, str(HERE.parents[1] / "v8-tactical-decisions/roads"))
from award_road import equivalent_edges, site_options
from race import predict


def after_road(view, root):
    """Project public piece ownership, score, card payment and bank before pricing a site."""
    state, holder = root.state, root.holder
    seat = view.player_id
    own_roads = tuple(sorted(r.edge for r in state.roads if r.owner == seat))
    blockers = tuple(sorted(b.vertex for b in state.buildings if b.owner != seat))
    length = _trail(view.board, own_roads, blockers)
    players = []
    for p in view.players:
        has_award = p.player_id == holder
        updates = {
            "victory_points": p.victory_points + 2 * (int(has_award) - int(p.has_longest_road)),
            "has_longest_road": has_award,
        }
        if p.player_id == seat:
            updates.update(
                resource_count=sum(state.hand), roads_left=state.roads_left, longest_road=length
            )
        players.append(replace(p, **updates))
    beliefs = tuple(
        replace(
            b,
            expected=tuple(map(float, state.hand)),
            lower=state.hand,
            upper=state.hand,
            variance=(0.0,) * len(state.hand),
            exact=True,
        )
        if b.player_id == seat
        else b
        for b in view.beliefs
    )
    bank = (
        tuple(v + a - b for v, a, b in zip(view.bank, view.hand, state.hand, strict=True))
        if view.bank is not None
        else None
    )
    # The race model checks whether a player already chose to pass. No branch has passed.
    return replace(
        view, roads=state.roads, players=tuple(players), hand=state.hand, beliefs=beliefs, bank=bank
    )


def options(view, stock, tracker, pool):
    if pool is not None:
        plans = site_options(view, pool[1])
        return {
            e: (None if plan is None else (plan["site"], tuple(plan["path"]), plan["value"]))
            for e, plan in plans.items()
        }
    _, routes, prices = _road_options(
        view, stock, tracker.route, view.players[view.player_id].roads_left
    )
    choices = {}
    for vertex, path in routes.items():
        if len(path) > 2 or prices[vertex].score <= 0:
            continue
        edge = path[0]
        candidate = vertex, path, prices[vertex].score
        if (
            vertex == tracker.target
            and edge == stock.target
            or edge not in choices
            or (
                not (edge == stock.target and choices[edge][0] == tracker.target)
                and (candidate[2], -vertex) > (choices[edge][2], -choices[edge][0])
            )
        ):
            choices[edge] = candidate
    if stock.target not in choices or choices[stock.target][0] != tracker.target:
        return {}
    # Bound work and exclude unattractive expeditions before estimating who gets there.
    best = sorted((e for e in choices if e != stock.target), key=lambda e: (-choices[e][2], e))[:3]
    return {e: choices[e] for e in (stock.target, *best)}


def forecast_site(view, edge, site, path, value):
    prob = predict(view, site)
    # Open sites retain their long-run economic value, with an explicit short-run arrival premium.
    utility = value * (1 - prob["rival_first"] - prob["own_adjacent"]) + 4 * prob["own_exact"]
    return {
        "edge": edge,
        "site": site,
        "route": list(path),
        "value": value,
        "probability": prob,
        "utility": utility,
    }


class RaceRoad(PlannerPolicy):
    def __init__(self, *, shadow=False, only_version=None):
        super().__init__()
        self.shadow = shadow
        self.only_version = only_version
        self.stats = Counter()
        self.decisions = []
        self.menus = []
        self.stopped = False

    def act(self, view):
        stock = super().act(view)
        if (
            self.stopped
            or (self.only_version is not None and view.context.version != self.only_version)
            or stock.kind != "BUILD_ROAD"
            or not _context_supported(view)
            or view.context.free_roads
            or view.rules != RulesConfig.standard()
        ):
            return stock
        self.stats["paid_roads"] += 1
        tracker = self.destination_plan
        if (
            view.own_victory_points >= 7
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) >= 9
            or not view.players[view.player_id].settlements_left
            or self._finisher.certified_action is stock
            or immediate_win_action(view) is not None
        ):
            return stock
        pool = equivalent_edges(view, stock)
        funded = self._economy.committed_action is stock
        pending = (
            self._economy._remaining
            if self._economy._route_turn == view.context.turn_number
            else ()
        )
        if pending or (funded and pool is None):
            return stock
        if pool is None:
            d = tracker.last_decision
            if (
                d is None
                or tracker._last_view is not view
                or d.reason != "road_to_destination"
                or d.selected is not stock
                or not d.route
                or d.route[0] != stock.target
            ):
                return stock
        elif len(pool[1]) < 2:
            return stock
        plans = options(view, stock, tracker, pool)
        if len(plans) < 2 or not any(plan for e, plan in plans.items() if e != stock.target):
            return stock
        race = _PublicRace(view)
        actions = {a.target: a for a in view.legal_actions if a.kind == "BUILD_ROAD"}
        original = race._project_root(stock)
        if original is None:
            return stock
        so, ho, _ = race._turn(original.state, original.holder, frozenset())
        ceiling = race.points(so, ho)
        if ceiling >= view.rules.victory_points:
            return stock
        post0 = after_road(view, original)
        length = post0.players[view.player_id].longest_road
        choices = []
        for edge, plan in plans.items():
            if plan is None:
                continue
            root = race._project_root(actions[edge])
            if root is None or root.holder != original.holder:
                continue
            post = post0 if edge == stock.target else after_road(view, root)
            # Keep stock's immediate trail length when it claims the award or extends its lead.
            if (
                original.holder == view.player_id
                and post.players[view.player_id].longest_road < length
            ):
                continue
            state, holder, _ = race._turn(root.state, root.holder, frozenset())
            if race.points(state, holder) < ceiling:
                continue
            choices.append(forecast_site(post, edge, *plan))
        current = next((c for c in choices if c["edge"] == stock.target), None)
        alternatives = [c for c in choices if c["edge"] != stock.target]
        if not alternatives:
            return stock
        root = {
            "turn": view.context.turn_number,
            "version": view.context.version,
            "own": view.own_victory_points,
            "stock": stock.target,
            "selected": stock.target,
            "remembered": tracker.target,
            "remembered_route": list(tracker.route),
            "award": pool is not None,
            "holder": original.holder,
            "points_now": race.points(original.state, original.holder),
            "points_after_funding": ceiling,
            "stock_site": current["site"] if current else None,
            "options": choices,
            "status": "kept",
        }
        self.menus.append(root)
        self.stats["compared"] += 1
        if current:
            contenders = [
                c
                for c in alternatives
                if c["value"] + 2 >= current["value"]
                and c["probability"]["rival_first"] + 0.08 <= current["probability"]["rival_first"]
                and c["utility"] >= current["utility"] + 0.75
            ]
        else:
            # An equal-award road without a funded stock site has no comparable baseline price.
            contenders = [
                c
                for c in alternatives
                if pool
                and c["probability"]["own_exact"] >= 0.35
                and c["probability"]["rival_first"] <= 0.15
            ]
        if not contenders:
            return stock
        best = max(contenders, key=lambda c: (c["utility"], c["value"], -c["edge"]))
        root.update(
            status="switch", selected=best["edge"], target=best["site"], route=best["route"]
        )
        self.stopped = True
        if self.shadow:
            return stock
        self.stats["fired"] += 1
        self.decisions.append(root)
        # Update only the destination this paid road actually serves. Later legal decisions,
        # preserved funding state, trades, and lifecycle checks belong to the same live v8.
        previous = tracker.target
        tracker.target, tracker.route, tracker.source = (
            best["site"],
            tuple(best["route"]),
            "expansion",
        )
        tracker._alternate = None
        tracker._last_view = view
        tracker._record(stock, actions[best["edge"]], previous, "race_to_destination")
        return actions[best["edge"]]
