"""Practice opponent trained on championship openings and human spending decisions."""

from dataclasses import replace

from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation, PublicPlayer, ResourceVector, TradeOffer
from ..settlement_sites import connected_settlement_sites, settlement_exclusion
from .destination_followthrough import award_road_length
from .destination_roads import _routes
from .human_opening import choose_opening
from .human_spending import spending_kind, supports_spending
from .policy import PlannerPolicy, _PlannerEconomy
from .public_turn_planner import _PublicContract
from .race_to_ten import _as_intention, _PublicRace
from .road_continuation import _distances


def _building_goal(view: Observation, own: PublicPlayer) -> str | None:
    if own.settlements_left:
        if connected_settlement_sites(view.board, view.buildings, view.roads, own.player_id):
            return "BUILD_SETTLEMENT"
    elif own.cities_left and any(b.owner == own.player_id and b.level == 1 for b in view.buildings):
        return "BUILD_CITY"
    return None


def _fund_building(view: Observation, goal: str) -> Action | None:
    """Take the first legal exchange of a payable build, then recheck the next menu."""
    trades = {a: a for a in view.legal_actions if a.kind == "MARITIME_TRADE"}
    if not trades:
        return None
    try:
        race = _PublicRace(view)
    except _PublicContract:
        return None
    route = race._fund(race.initial, PUBLIC_BUILD_COSTS[goal])
    return trades.get(_as_intention(route[0])) if route else None


def _can_spare(hand: ResourceVector, give: ResourceVector, cost: ResourceVector) -> bool:
    return all(
        paid <= max(0, held - need) for held, paid, need in zip(hand, give, cost, strict=True)
    )


def _purposeful_roads(view: Observation, own: PublicPlayer, goal: str | None) -> tuple[Action, ...]:
    roads = tuple(a for a in view.legal_actions if a.kind == "BUILD_ROAD")
    lengths = {a: award_road_length(view, own, a.target) for a in roads}
    best = max(lengths.values(), default=0)
    if best:
        return tuple(a for a in roads if lengths[a] == best)
    if not own.settlements_left:
        return ()

    if goal == "BUILD_SETTLEMENT":
        # We already have a site. Pay for another only with spare wood and brick,
        # and only if this one road opens the alternative immediately.
        if not _can_spare(view.hand, PUBLIC_BUILD_COSTS["BUILD_ROAD"], PUBLIC_BUILD_COSTS[goal]):
            return ()
        limit = 1
    else:
        excluded = settlement_exclusion(view.board, view.buildings)
        distances = _distances(view, view.roads, own.roads_left)
        nearest = min((n for site, n in distances.items() if site not in excluded), default=None)
        if nearest is None:
            return ()
        limit = min(own.roads_left, max(3, nearest))

    first_edges = {
        path[0]
        for paths in _routes(view, limit).values()
        for path in paths
        if path and len(path) == len(paths[0])
    }
    return tuple(a for a in roads if a.target in first_edges)


class _TournamentEconomy(_PlannerEconomy):
    def _ordinary(self, view: Observation) -> Action:
        kind = spending_kind(view)
        if kind is None:
            return super()._ordinary(view)

        own = next(p for p in view.players if p.player_id == view.player_id)
        goal = _building_goal(view, own)
        if goal:
            builds = tuple(a for a in view.legal_actions if a.kind == goal)
            if builds:
                return self._pick(view, builds)

        incumbent = super()._ordinary(view)
        if incumbent.kind.startswith("PLAY_"):
            return incumbent
        if goal and (goal == "BUILD_CITY" or kind in ("BUILD_ROAD", "MARITIME_TRADE", "END_TURN")):
            trade = _fund_building(view, goal)
            if trade is not None:
                return trade
        if kind == "BUILD_ROAD":
            candidates = _purposeful_roads(view, own, goal)
            if not candidates:
                cities = tuple(a for a in view.legal_actions if a.kind == "BUILD_CITY")
                if cities:
                    return self._pick(view, cities)
                return next(a for a in view.legal_actions if a.kind == "END_TURN")
        elif goal and kind == "MARITIME_TRADE":
            cost = PUBLIC_BUILD_COSTS[goal]
            candidates = tuple(
                a
                for a in view.legal_actions
                if a.kind == kind
                and _can_spare(view.hand, a.give, cost)
                and any(
                    got and held < need
                    for got, held, need in zip(a.receive, view.hand, cost, strict=True)
                )
            )
            if not candidates:
                return next(a for a in view.legal_actions if a.kind == "END_TURN")
        else:
            candidates = tuple(a for a in view.legal_actions if a.kind == kind)
        if incumbent in candidates:
            return incumbent
        return self._pick(view, candidates)

    def _pick(self, view: Observation, candidates: tuple[Action, ...]) -> Action:
        if len(candidates) == 1:
            return candidates[0]
        # Tournament midgame records describe the purchase, but omit its coordinates.
        # Use the planner to choose a site, trade basket or card target within that kind.
        return self.raw.act(replace(view, legal_actions=candidates))


class HumanTournamentPolicy(PlannerPolicy):
    """Use human choices inside V8's legal targeting and tactical win search."""

    identity = "human-tournament-v2"
    _economy_type = _TournamentEconomy

    def __init__(self, *, return_survival: bool = False):
        # Human choices govern ordinary spending and opening placement. Keep the
        # planner's legal targeting, verified finishes, card tactics and offer pricing.
        super().__init__(
            funding=False,
            destination_planning=False,
            learned_trades=True,
            hidden_vp_timing=True,
            return_survival=return_survival,
            road_building_finish=True,
            exact_trades=False,
            fourth_seat_road_grant=False,
        )
        self._city_saving = None
        self.identity = type(self).identity

    def act(self, view: Observation) -> Action:
        incumbent = super().act(view)
        if view.context.kind in ("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"):
            return choose_opening(view, incumbent)
        return incumbent

    def propose(self, view: Observation) -> TradeOffer | None:
        # Practice asks for an offer before it asks for a move. Claim a payable
        # site first, and keep the resources reserved for it when considering offers.
        if not supports_spending(view):
            return super().propose(view)
        own = next(p for p in view.players if p.player_id == view.player_id)
        goal = _building_goal(view, own)
        if goal and any(a.kind == goal for a in view.legal_actions):
            return None
        offer = super().propose(view)
        if (
            goal
            and offer is not None
            and not _can_spare(view.hand, offer.give, PUBLIC_BUILD_COSTS[goal])
        ):
            return None
        return offer
