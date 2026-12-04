"""Price and complete high-production point builds on the pinned V9 market."""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from .consequences import PUBLIC_BUILD_COSTS
from .contracts import Action
from .dynamic_trade_policy import (
    DynamicTradePolicy,
    _best_quote,
    _partner_values,
    _Price,
    _prices_for_goals,
    _public_hands,
    _Purchases,
)
from .incoming_trade_risk import assess_incoming, hand_after_trade
from .planner.road_plan_value import board_production
from .settlement_sites import connected_settlement_sites


@dataclass(frozen=True)
class _Build:
    action: Action
    cost: tuple[int, ...]
    production: float


def _builds(view):
    """One legal location per point recipe, chosen by the income it would add."""
    actor = view.player_id
    player = next(p for p in view.players if p.player_id == actor)
    production = board_production(view.board)
    pips = production.pips.sum(axis=1)
    homes = [b.vertex for b in view.buildings if b.owner == actor and b.level == 1]
    sites = connected_settlement_sites(view.board, view.buildings, view.roads, actor)
    options = []
    for kind, locations, pieces in (
        ("BUILD_CITY", homes, player.cities_left),
        ("BUILD_SETTLEMENT", sites, player.settlements_left),
    ):
        if not pieces or not locations:
            continue
        target = max(locations, key=lambda x: (pips[x], -x))
        if pips[target] >= 6:
            options.append(
                _Build(Action(kind, target=target), PUBLIC_BUILD_COSTS[kind], float(pips[target]))
            )
    return sorted(options, key=lambda build: -build.production)


def _funded(hand, plans):
    return next((plan for plan in plans if all(h >= c for h, c in zip(hand, plan.cost))), None)


def _alternate(view, history, incumbent, plans, incumbent_goal):
    """Value an exact build now against the incumbent offer and trading with the bank."""
    hand = np.array(view.hand)
    incumbent_pips = incumbent_goal.production if incumbent_goal else 0.0
    outside_hands = [
        hand,
        *(hand - a.give + a.receive for a in view.legal_actions if a.kind == "MARITIME_TRADE"),
    ]
    outside_pips = max((b.production for h in outside_hands if (b := _funded(h, plans))), default=0)
    targets = tuple(b.cost for b in plans if b.production >= max(incumbent_pips, outside_pips) + 2)
    if not targets:
        return incumbent
    inverse = {(t.receive, t.give) for t in history.settled}
    base_terms = (incumbent.give, incumbent.receive)
    prices = [_Price(*base_terms, ())]
    candidate = [_funded(hand - incumbent.give + incumbent.receive, plans)]
    for price in _prices_for_goals(view.hand, targets):
        terms = (price.give, price.receive)
        if terms == base_terms or terms in inverse:
            continue
        build = _funded(hand - price.give + price.receive, plans)
        if build is not None and build.cost in targets:
            prices.append(price)
            candidate.append(build)
    if len(prices) == 1:
        return incumbent
    give = np.array([p.give for p in prices])
    receive = np.array([p.receive for p in prices])
    own = _Purchases(view, view.player_id)
    underlying = own.evaluate(hand - give + receive) - max(own.evaluate(np.asarray(outside_hands)))
    # Value the expected extra cards over the next two rotations. This premium
    # enters our choice of terms but never the seller's estimate of our willingness.
    bonus = np.array(
        [max(0.0, b.production - outside_pips) * (8 / 36) if b else 0.0 for b in candidate]
    )
    partners = view.context.eligible_partners
    odds = np.zeros((len(partners), len(prices)))
    gains = np.zeros_like(odds)
    for i, seat in enumerate(partners):
        hands = _public_hands(view, seat)
        if not len(hands):
            continue
        odds[i], gains[i], _ = _partner_values(view, seat, hands, give, receive, underlying)
        player = next(p for p in view.players if p.player_id == seat)
        if player.victory_points >= view.rules.victory_points - 3:
            seller = _Purchases(view, seat)
            payable = (hands[None, :, :] >= receive[:, None, :]).all(axis=-1)
            after = hands[None, :, :] + (give - receive)[:, None, :]
            newly_winning = seller.can_win(after) & ~seller.can_win(hands)
            # An immediate production premium cannot justify giving a known supplier
            # a newly funded winning build on its turn.
            certainly_funds_win = payable.any(axis=1) & (newly_winning | ~payable).all(axis=1)
            odds[i, certainly_funds_win] = 0.0
        for j, price in enumerate(prices):
            if (seat, price.give, price.receive) in history.declined or (
                j == 0 and seat not in incumbent.audience
            ):
                odds[i, j] = 0
    choice = _best_quote(prices, list(partners), odds, gains + bonus)
    if choice is None or (choice.give, choice.receive) == base_terms:
        return incumbent
    return choice


class TempoTradePolicy(DynamicTradePolicy):
    trade_identity = "v10-tempo-trade"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()
        self.pending = None

    def _pending_action(self, view):
        if self.pending is None or view.context.kind not in ("PLAY_TURN", "TURN"):
            return None
        turn, seat, hand, action = self.pending
        if (turn, seat, hand) == (
            view.context.turn_number,
            view.player_id,
            view.hand,
        ) and action in view.legal_actions:
            return action
        return None

    def propose_quote(self, view, history):
        if self._pending_action(view) is not None:
            return None
        self.pending = None
        incumbent = super().propose_quote(view, history)
        if incumbent is None or view.own_victory_points > 6:
            return incumbent
        plans = _builds(view)
        if not plans:
            return incumbent
        available = _funded(view.hand, plans)
        incumbent_goal = _funded(
            hand_after_trade(view.hand, incumbent.give, incumbent.receive), plans
        )
        choice = _alternate(view, history, incumbent, plans, incumbent_goal)
        if choice != incumbent:
            self.research_changes["offer_redirected_to_build"] += 1
        hand = hand_after_trade(view.hand, choice.give, choice.receive)
        goal = _funded(hand, plans)
        if goal is not None and (not available or goal.production >= available.production + 2):
            self.pending = (view.context.turn_number, view.player_id, hand, goal.action)
        return choice

    def act(self, view):
        incumbent = self.stock.act(view)
        build = self._pending_action(view)
        if build is not None:
            self.pending = None
            if incumbent.kind == build.kind:
                self.research_changes["funded_build_followed"] += 1
                return incumbent
            if not self._has_finish(view):
                self.research_changes["funded_build_committed"] += 1
                return build
        if view.context.kind != "TRADE_RESPONSE" or incumbent.kind != "ACCEPT_TRADE":
            return incumbent
        offer = view.context.offer
        proposer = next(p for p in view.players if p.player_id == offer.proposer)
        if proposer.victory_points < max(5, view.own_victory_points):
            return incumbent
        risk = assess_incoming(view)
        if risk.own_gain <= 0 and risk.new_point_share >= 0.75:
            self.research_changes["leading_buyer_denied_point"] += 1
            return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
        return incumbent
