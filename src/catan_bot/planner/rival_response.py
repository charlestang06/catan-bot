"""Compare the rival's next purchase before committing an expansion or a trade."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from ..board import RulesConfig
from ..consequences import PUBLIC_BUILD_COSTS
from ..contracts import Action, Observation, TradeOffer
from ..incoming_trade_risk import affordable_build_points, hand_after_trade, point_build_options
from ..settlement_sites import settlement_exclusion, settlement_site_distances
from .policy import PlannerPolicy
from .rival_destination import RivalDestinationPlanner
from .rival_purchase import forecast_rival_purchase
from .road_plan_value import board_production

_STANDARD = RulesConfig.standard()


@dataclass(frozen=True)
class TradeExposure:
    rival: int
    site: int
    before: float
    after: float


def trade_exposure(
    view: Observation, offer: TradeOffer, remembered: int | None = None
) -> TradeExposure | None:
    """Compare the same rival's feasible purchases with and without this exchange."""
    if view.rules != _STANDARD or view.schema_version != 1:
        return None
    me = view.player_id
    if me not in (offer.proposer, offer.recipient) or offer.proposer == offer.recipient:
        return None
    outgoing = me == offer.proposer
    rival = offer.recipient if outgoing else offer.proposer
    if view.context.turn_owner != offer.proposer:
        return None
    excluded = settlement_exclusion(view.board, view.buildings)
    own_sites = settlement_site_distances(view, me, excluded)
    if not own_sites:
        return None
    opponent_sites = settlement_site_distances(view, rival, excluded)
    board = board_production(view.board)
    sites = [
        site
        for site in own_sites
        if (site == remembered or site in board.ports or sum(board.pips[site]) >= 5)
        and (
            site in opponent_sites
            or any(v in opponent_sites for v in board.edges_by_neighbor[site])
        )
    ]
    if not sites:
        return None

    give, receive = offer.for_player(me)
    hand = hand_after_trade(view.hand, give, receive)
    if min(hand) < 0:
        return None
    options = point_build_options(view, me)
    points = affordable_build_points(hand, options)
    if points and points + view.own_victory_points >= view.rules.victory_points:
        return None
    own_gain = max(0, points - affordable_build_points(view.hand, options))
    if outgoing:
        # The proposer can spend before any recipient receives a turn.
        settlement = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
        road = PUBLIC_BUILD_COSTS["BUILD_ROAD"]
        sites = [
            site
            for site in sites
            if any(
                h < price + own_sites[site] * r
                for h, price, r in zip(hand, settlement, road, strict=True)
            )
        ]
    if not sites:
        return None

    rival_give, rival_get = offer.for_player(rival)
    rolls = (rival - me) % len(view.players) if outgoing else 0
    # Condition both alternatives on the rival being able to deliver its side.
    before = forecast_rival_purchase(view, rival, required=rival_give, rolls=rolls)
    after = forecast_rival_purchase(
        view, rival, give=rival_give, receive=rival_get, required=rival_give, rolls=rolls
    )
    if not before.support or not after.support:
        return None
    priced = [
        TradeExposure(
            rival,
            site,
            before.closure_probability(view.board, site),
            after.closure_probability(view.board, site),
        )
        for site in sites
    ]
    risk = max(priced, key=lambda r: (r.after - r.before, r.after, r.site == remembered, -r.site))
    # A real scoring purchase for us raises the cost of refusing. The partner
    # must both be likely to buy this site and materially depend on our cards.
    if risk.after >= 0.50 and risk.after - risk.before >= 0.30 + 0.15 * own_gain:
        return risk
    return None


class RivalResponsePlanner(PlannerPolicy):
    """Opt-in v8 planner that prices destination preemption after actions and trades."""

    def __init__(self, config=None, *, trade_responses=True, road_decisions=True, **options):
        super().__init__(config, **options)
        self._trade_responses = trade_responses
        self._destinations = RivalDestinationPlanner() if road_decisions else None
        if trade_responses or road_decisions:
            self.identity += "+rival-purchase"
        if trade_responses:
            self.trade_identity += "+rival-purchase"
        self.changes = Counter()
        self.last_change = None
        self._act_cache = None
        self._offer_cache = None

    def _target(self):
        return self.destination_plan.target if self.destination_plan is not None else None

    def _record(self, view, kind, site, stock, selected, **details):
        self.changes[kind] += 1
        self.last_change = {
            "kind": kind,
            "turn": view.context.turn_number,
            "version": view.context.version,
            "site": site,
            "stock": stock,
            "selected": selected,
            **details,
        }

    def _record_trade(self, view, kind, risk, stock, selected):
        self._record(
            view,
            kind,
            risk.site,
            stock,
            selected,
            rival=risk.rival,
            risk_before=risk.before,
            risk_after=risk.after,
        )

    def act(self, view: Observation) -> Action:
        if self._act_cache is not None and self._act_cache[0] == view:
            _, choice, self.last_change = self._act_cache
            return next(a for a in view.legal_actions if a == choice)
        self.last_change = None
        stock = super().act(view)
        choice = stock
        if self._destinations is not None:
            choice = self._destinations.choose(view, stock, self)
            if choice != stock:
                decision = self._destinations.last_decision
                kind = "road" if stock.kind == choice.kind == "BUILD_ROAD" else "spending"
                self._record(
                    view, kind, decision.site, stock.kind, choice.kind, reason=decision.reason
                )
        if self._trade_responses and stock.kind == "ACCEPT_TRADE" and view.context.offer:
            offer = view.context.offer
            reject = next(
                (
                    a
                    for a in view.legal_actions
                    if a.kind == "REJECT_TRADE" and a.offer_id == offer.offer_id
                ),
                None,
            )
            if reject is not None:
                risk = trade_exposure(view, offer, self._target())
                if risk is not None:
                    self._record_trade(view, "trade_response", risk, stock.kind, reject.kind)
                    choice = reject
        self._act_cache = view, choice, self.last_change
        return choice

    def propose(self, view: Observation) -> TradeOffer | None:
        if self._offer_cache is not None and self._offer_cache[0] == view:
            _, choice, self.last_change = self._offer_cache
            return choice
        self.last_change = None
        offer = super().propose(view)
        choice = offer
        if self._trade_responses and offer is not None:
            risk = trade_exposure(view, offer, self._target())
            if risk is not None:
                self._record_trade(view, "trade_offer", risk, "OFFER", "PASS")
                choice = None
        self._offer_cache = view, choice, self.last_change
        return choice
