"""Price how much refusing a bid can prevent when another seller can fill it."""

from collections import Counter

import numpy as np

from .dynamic_trade_policy import DynamicTradePolicy, _public_hands, _Purchases
from .incoming_trade_risk import protect_against_winning_trade
from .planner.v9_trade import _current_accept_action


def _weight(buyer, seller):
    return float(np.clip(np.exp(0.35 * (buyer - seller)) / 3, 0.14, 1))


def competitive_reply(view, incumbent):
    if view.context.kind != "TRADE_RESPONSE":
        return incumbent
    consent = _current_accept_action(view)
    if consent is None:
        return incumbent
    refuse = next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
    if protect_against_winning_trade(view, consent) != consent:
        return refuse
    seller = view.player_id
    bid = view.context.offer
    buyer = bid.proposer
    seats = {p.player_id: p for p in view.players}
    hand = np.asarray(view.hand)
    net = np.asarray(bid.give) - bid.receive
    ours = _Purchases(view, seller)
    gain = float(ours.evaluate(hand + net) - ours.evaluate(hand))
    buyer_hands = _public_hands(view, buyer)
    buyer_hands = buyer_hands[(buyer_hands >= bid.give).all(axis=1)]
    if not len(buyer_hands) or gain < -0.05:
        return incumbent
    theirs = _Purchases(view, buyer)
    after = buyer_hands - net
    buyer_gain = max(0.0, float(np.mean(theirs.evaluate(after) - theirs.evaluate(buyer_hands))))
    finish_risk = float(np.mean(theirs.can_win(after) & ~theirs.can_win(buyer_hands)))
    pressure = _weight(seats[buyer].victory_points, view.own_victory_points)

    chances = []
    for seat, p in seats.items():
        if seat in (buyer, seller) or p.resource_count < sum(bid.receive):
            continue
        holdings = _public_hands(view, seat)
        payable = (holdings >= bid.receive).all(axis=1)
        if not payable.any():
            continue
        before = holdings[payable]
        rival = _Purchases(view, seat)
        rival_gain = rival.evaluate(before + net) - rival.evaluate(before)
        exposure = _weight(seats[buyer].victory_points, p.victory_points) * buyer_gain
        consent_odds = 1 / (1 + np.exp(np.clip(-7.5 * (rival_gain - exposure), -35, 35)))
        # Only our invitation is visible. A different seller may be invited now
        # or in the active player's remaining negotiation windows.
        odds = 0.7 * payable.mean() * consent_odds.mean()
        benefit = float(np.average(np.maximum(0.0, rival_gain), weights=consent_odds))
        chances.append((odds, _weight(p.victory_points, view.own_victory_points) * benefit))
    fallback = min(0.9, 1.0 - np.prod([1.0 - p for p, _ in chances]))
    displaced = sum(p * g for p, g in chances) / max(1e-8, sum(p for p, _ in chances))
    advantage = gain - (1 - fallback) * pressure * buyer_gain - 3 * finish_risk + fallback * displaced
    if abs(advantage) < 0.07:
        return incumbent
    return consent if advantage > 0 else refuse


class CompetitiveSeller(DynamicTradePolicy):
    trade_identity = "competing-sellers"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def act(self, view):
        incumbent = self.stock.act(view)
        move = competitive_reply(view, incumbent)
        if move != incumbent:
            self.research_changes[f"competition_to_{move.kind}"] += 1
        return move
