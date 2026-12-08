"""Reprice named settlement destinations against the purchases each rival can make next."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import prod

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation
from ..settlement_sites import settlement_exclusion, settlement_site_distances
from .destination_followthrough import _cuts_rival_road, _preserves_road_award
from .destination_roads import _routes
from .funding import _after_spending
from .public_turn_planner import PlannedStep, _context_supported, _PublicContract
from .race_to_ten import _PublicRace, _trail_length
from .rival_purchase import forecast_rival_purchase
from .road_plan_value import HORIZON, board_production, price_expansion_sites

_ROAD, _SETTLE = "BUILD_ROAD", "BUILD_SETTLEMENT"
_STANDARD = RulesConfig.standard()


@dataclass(frozen=True)
class DestinationReplyDecision:
    reason: str
    stock_site: int | None
    site: int | None
    stock_exposure: float
    alternate_exposure: float
    advantage: float


@dataclass(frozen=True)
class _Option:
    action: Action
    site: int
    route: tuple[int, ...]


def _material(view):
    """Inputs to route affordability and rival purchasing, independent of menu order."""
    return (
        view.hand,
        frozenset(view.roads),
        frozenset(view.buildings),
        view.beliefs,
        view.bank,
        view.players,
        view.robber_tile,
    )


def _project_view(race, state, holder):
    view = race.view
    players = []
    for player in view.players:
        seat = player.player_id
        award = 2 * (int(holder == seat) - int(player.has_longest_road))
        own = seat == view.player_id
        edges = tuple(view.board.edges[r.edge] for r in state.roads if r.owner == seat)
        blockers = frozenset(b.vertex for b in state.buildings if b.owner != seat)
        pieces = (
            {
                "resource_count": sum(state.hand),
                "roads_left": state.roads_left,
                "settlements_left": state.settlements_left,
                "cities_left": state.cities_left,
            }
            if own
            else {}
        )
        players.append(
            replace(
                player,
                has_longest_road=holder == seat,
                longest_road=_trail_length(edges, blockers),
                victory_points=player.victory_points
                + award
                + (state.building_point_gain if own else 0),
                **pieces,
            )
        )
    beliefs = tuple(
        replace(
            b,
            lower=state.hand,
            upper=state.hand,
            expected=tuple(map(float, state.hand)),
            exact=True,
            variance=(0.0,) * 5,
        )
        if b.player_id == view.player_id
        else b
        for b in view.beliefs
    )
    return replace(
        view,
        roads=state.roads,
        buildings=state.buildings,
        hand=state.hand,
        bank=state.bank_lower if state.bank_lower == state.bank_upper else None,
        beliefs=beliefs,
        players=tuple(players),
        legal_actions=(),
    )


class _Branch:
    def __init__(self, race, option, endangered):
        self.option = option
        data = _after_spending(race, option.action)
        if data is None:
            raise _PublicContract("unsupported purchase")
        self.root_state, self.root_holder = state, holder = data
        self.funded = option.action.kind == _SETTLE
        # Only promise a second purchase when the road leaves the complete payment in hand.
        if (
            option.action.kind == _ROAD
            and len(option.route) == 1
            and all(h >= c for h, c in zip(state.hand, PUBLIC_BUILD_COSTS[_SETTLE], strict=True))
        ):
            after = race._play(state, holder, (PlannedStep(_SETTLE, option.site),))
            if after is not None:
                state, holder = after
                self.funded = True
        self.state, self.holder = state, holder
        self.post = _project_view(race, state, holder)
        self.available = (
            _routes(self.post, min(2, state.roads_left)) if state.settlements_left else {}
        )
        self.owned = {b.vertex for b in state.buildings if b.owner == race.actor}
        self.blocked = settlement_exclusion(self.post.board, state.buildings)
        # Taking a settlement can cut a rival's road, and pointing a new road can change
        # which of its alternatives it wants. Each branch gets its own rival distribution.
        self.replies = [
            forecast_rival_purchase(
                self.post,
                rival.player_id,
                rolls=(rival.player_id - race.actor) % len(race.view.players),
            )
            for rival in race.rivals
            if rival.player_id in endangered
        ]
        self._values = {}

    def exposure(self, site):
        if site in self.blocked:
            return 0.0
        return 1 - prod(1 - q.closure_probability(self.post.board, site) for q in self.replies)

    def site_value(self, site):
        if site not in self._values:
            board = board_production(self.post.board)
            value = 1 + sum(board.pips[site]) / 18 + 0.15 * (site in board.ports)
            if site in self.owned:
                access = 1.0
            elif site in self.available:
                distance = len(self.available[site][0])
                price = price_expansion_sites(self.post, (site,), roads_to_pay=distance)[site]
                access = price.score / (2 * HORIZON) * (1 - self.exposure(site))
            else:
                access = 0.0
            self._values[site] = float(value * access)
        return self._values[site]

    def value(self, other):
        first, second = self.site_value(self.option.site), self.site_value(other)
        neighbors = board_production(self.post.board).edges_by_neighbor[self.option.site]
        # Count at most one settlement when the distance rule makes the pair exclusive.
        compatible = other not in neighbors and other != self.option.site
        portfolio = max(first, second) + (0.5 * min(first, second) if compatible else 0.0)
        # The rival may take a city or an award elsewhere even when both named sites survive.
        pressure = max((r.expected_points for r in self.replies), default=0.0)
        return portfolio - 0.3 * pressure


def _option_menu(view, ordinary, tracker, me):
    legal = {(a.kind, a.target): a for a in view.legal_actions if a.kind in (_ROAD, _SETTLE)}
    paths = _routes(view, min(me.roads_left, 2))
    options = []
    for site, routes in paths.items():
        route = min(
            routes, key=lambda r: (len(r), r != tracker.route, r[:1] != (ordinary.target,), r)
        )
        if not route:
            act = legal.get((_SETTLE, site))
        else:
            act = legal.get((_ROAD, route[0]))
        if act is None:
            continue
        # A settlement spend can be redirected only to another settlement payable this turn.
        if (
            ordinary.kind == _SETTLE
            and route
            and (
                len(route) != 1
                or any(
                    h < a + b
                    for h, a, b in zip(
                        view.hand,
                        PUBLIC_BUILD_COSTS[_ROAD],
                        PUBLIC_BUILD_COSTS[_SETTLE],
                        strict=True,
                    )
                )
            )
        ):
            continue
        options.append(_Option(act, site, route))
    current = next(
        (
            o
            for o in options
            if o.action == ordinary and (ordinary.kind == _SETTLE or o.site == tracker.target)
        ),
        None,
    )
    if current is None:
        return None, ()
    # Bound board/purchase projections, retaining the highest-production reachable alternatives.
    board = board_production(view.board)

    def economic(o):
        return sum(board.pips[o.site]) + 1.5 * (o.site in board.ports) - 2 * len(o.route)

    alternatives = sorted(
        (o for o in options if o.action != ordinary), key=lambda o: (-economic(o), o.site)
    )
    return current, tuple(alternatives[:3])


class RivalDestinationPlanner:
    """A decision-local price of a road or a fully funded road plus settlement."""

    def __init__(self):
        self.last_decision: DestinationReplyDecision | None = None
        self.watched_sites: tuple[int, ...] = ()
        self._last_view: Observation | None = None
        self._last_action: Action | None = None
        self._pending_site: int | None = None
        self._pending_turn = None
        self._pending_position = None

    def choose(self, view, ordinary, planner):
        if self._last_view is not None and view == self._last_view:
            return next((a for a in view.legal_actions if a == self._last_action), ordinary)
        previous = self._last_view
        self._last_view, self._last_action = view, ordinary
        self.last_decision = None
        if previous is not None and (
            view.player_id != previous.player_id
            or view.board != previous.board
            or view.context.version < previous.context.version
        ):
            previous = None
            self._pending_site, self.watched_sites = None, ()
        if self.watched_sites:
            closed = settlement_exclusion(view.board, view.buildings)
            self.watched_sites = tuple(v for v in self.watched_sites if v not in closed)
        tracker = planner.destination_plan
        if (
            tracker is not None
            and tracker.target is not None
            and previous is not None
            and view.rules == _STANDARD
            and view.context.kind in ("TURN", "PLAY_TURN", "TRADE_RESPONSE")
            and (view.roads != previous.roads or view.buildings != previous.buildings)
        ):
            self._refresh_route(view, tracker)
        if (
            tracker is None
            or view.rules != _STANDARD
            or not _context_supported(view)
            or len(view.players) != 4
            or not 2 <= view.own_victory_points <= 6
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) >= 9
        ):
            return ordinary
        funding = planner._economy
        if (
            planner._finisher.certified_action is ordinary
            or getattr(funding, "committed_action", None) is ordinary
            or (
                getattr(funding, "_route_turn", None) == view.context.turn_number
                and getattr(funding, "_remaining", ())
            )
        ):
            self._pending_site = None
            return ordinary
        if self._pending_site is not None:
            site, self._pending_site = self._pending_site, None
            funded = next(
                (a for a in view.legal_actions if a.kind == _SETTLE and a.target == site), None
            )
            if (
                self._pending_turn == view.context.turn_number
                and funded is not None
                and self._pending_position == _material(view)
            ):
                self._last_action = funded
                self.last_decision = DestinationReplyDecision(
                    "complete_funded_settlement", tracker.target, site, 0, 0, 0
                )
                self._remember(tracker, view, ordinary, funded, site, ())
                return funded
        if ordinary.kind not in (_ROAD, _SETTLE):
            return ordinary
        me = next(p for p in view.players if p.player_id == view.player_id)
        if (
            not me.settlements_left
            or (ordinary.kind == _ROAD and _preserves_road_award(view, me, ordinary.target))
            or (ordinary.kind == _SETTLE and _cuts_rival_road(view, ordinary.target))
        ):
            return ordinary
        current, alternatives = _option_menu(view, ordinary, tracker, me)
        if not alternatives:
            return ordinary
        # Recompute after every material observation. Speculative funding decisions never
        # survive a trade, an occupied vertex, or a newly paid road without being repriced.
        board = board_production(view.board)
        area = {
            v for o in (current, *alternatives) for v in (o.site, *board.edges_by_neighbor[o.site])
        }
        excluded = settlement_exclusion(view.board, view.buildings)
        endangered = {
            p.player_id
            for p in view.players
            if p.player_id != view.player_id
            and area.intersection(settlement_site_distances(view, p.player_id, excluded))
        }
        if not endangered:
            return ordinary
        try:
            race = _PublicRace(view)
            stock = _Branch(race, current, endangered)
        except _PublicContract:
            return ordinary
        # The incumbent may find a better same-turn continuation than the named site.
        end, holder, _ = race._turn(stock.root_state, stock.root_holder, frozenset())
        floor = race.points(end, holder)
        if not all(reply.support for reply in stock.replies):
            return ordinary
        if floor >= view.rules.victory_points:
            return ordinary
        best = None
        watched = {}
        for option in alternatives:
            try:
                alternate = _Branch(race, option, endangered)
            except _PublicContract:
                continue
            if alternate.holder != stock.holder or not all(
                reply.support for reply in alternate.replies
            ):
                continue
            if race.own.has_longest_road and (
                next(p.longest_road for p in alternate.post.players if p.player_id == me.player_id)
                < next(p.longest_road for p in stock.post.players if p.player_id == me.player_id)
            ):
                continue
            # If the protected branch can buy the second site immediately, its order is safe.
            if option.site in stock.available:
                path = stock.available[option.site][0]
                cost = tuple(
                    s + len(path) * r
                    for s, r in zip(
                        PUBLIC_BUILD_COSTS[_SETTLE], PUBLIC_BUILD_COSTS[_ROAD], strict=True
                    )
                )
                if race._fund(stock.state, cost) is not None:
                    continue
            danger = stock.exposure(option.site)
            abandoned = alternate.exposure(current.site)
            own_danger = stock.exposure(current.site)
            watched[option.site] = max(watched.get(option.site, 0), danger)
            watched[current.site] = max(watched.get(current.site, 0), own_danger, abandoned)
            if max(danger, own_danger) < 0.18:
                continue
            advantage = alternate.value(current.site) - stock.value(option.site)
            if advantage < 0.12 or (best is not None and advantage <= best[0]):
                continue
            end, holder, _ = race._turn(alternate.state, alternate.holder, frozenset())
            if race.points(end, holder) < floor:
                continue
            best = (advantage, option, alternate, danger, abandoned)
        self.watched_sites = tuple(
            v for v in sorted(watched, key=lambda v: (-watched[v], v)) if watched[v] > 0
        )[:3]
        if best is None:
            return ordinary
        advantage, option, branch, danger, abandoned = best
        self.last_decision = DestinationReplyDecision(
            "rival_purchase_at_destination", current.site, option.site, danger, abandoned, advantage
        )
        self._remember(tracker, view, ordinary, option.action, option.site, option.route)
        if branch.funded and option.action.kind == _ROAD:
            self._pending_site, self._pending_turn = option.site, view.context.turn_number
            self._pending_position = _material(
                _project_view(race, branch.root_state, branch.root_holder)
            )
        self._last_action = option.action
        return option.action

    @staticmethod
    def _refresh_route(view, tracker):
        excluded = settlement_exclusion(view.board, view.buildings)
        if tracker.target in excluded:
            acquired = any(
                b.vertex == tracker.target and b.owner == view.player_id for b in view.buildings
            )
            if acquired or not tracker._switch_to_alternate(view, excluded):
                tracker._clear()
            return
        if not tracker.route:
            return
        owned = {r.edge for r in view.roads if r.owner == view.player_id}
        remaining = tuple(e for e in tracker.route if e not in owned)
        me = next(p for p in view.players if p.player_id == view.player_id)
        routes = _routes(view, min(3, me.roads_left)).get(tracker.target, ())
        if remaining in routes:
            tracker.route = remaining
        elif routes:
            tracker.route = routes[0]
        elif not tracker._switch_to_alternate(view, excluded):
            tracker._clear()

    @staticmethod
    def _remember(tracker, view, ordinary, action, site, route):
        previous = tracker.target
        tracker.target, tracker.route, tracker.source = site, route, "expansion"
        tracker._alternate = None
        tracker._last_view = view
        tracker._record(ordinary, action, previous, "rival_purchase_at_destination")
