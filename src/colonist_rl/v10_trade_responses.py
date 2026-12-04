"""Price an incoming exchange at the receiver's next turn, after likely production."""

from collections import Counter

import numpy as np

from .contracts import RESOURCES
from .dynamic_trade_policy import DynamicTradePolicy, _Purchases
from .incoming_trade_risk import protect_against_winning_trade
from .planner.road_plan_value import board_production
from .planner.v9_robber import _worlds
from .planner.v9_trade import _current_accept_action, _sample_hands


def _return_hands(view, hand, income, turns):
    rolls = _worlds()[0][:, :turns]
    hands = np.tile(hand, (len(rolls), 1))
    for roll in rolls.T:
        hands += income[roll]
        exposed = (roll == 7) & (hands.sum(axis=1) > view.rules.robber_discard_threshold)
        for row in np.flatnonzero(exposed):
            # Deterministic proportional loss; same roll and tie order for both offers.
            h = hands[row]
            loss = h // 2
            extra = h.sum() // 2 - loss.sum()
            loss[np.flatnonzero(h % 2)[:extra]] += 1
            h -= loss
    return hands


def price_reply(view, baseline, pressure):
    if view.context.kind != "TRADE_RESPONSE":
        return baseline
    accept = _current_accept_action(view)
    if accept is None:
        return baseline
    if protect_against_winning_trade(view, accept) != accept:
        return next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
    offer = view.context.offer
    plausible = _sample_hands(view, offer.proposer, offer.give)
    turns = (view.player_id - offer.proposer) % 4
    if not plausible or not turns:
        return baseline
    actor = next(p for p in view.players if p.player_id == offer.proposer)
    leaders = max(p.victory_points for p in view.players if p.player_id != view.player_id)
    net = np.asarray(offer.give) - offer.receive
    own = _Purchases(view, view.player_id)
    other = _Purchases(view, offer.proposer)
    layout = board_production(view.board)
    income = np.zeros((13, 5), dtype=int)
    current_robber = view.board.tiles[view.robber_tile]
    for b in view.buildings:
        if b.owner != view.player_id:
            continue
        income += b.level * layout.by_site_and_roll[b.vertex]
        if current_robber.number and b.vertex in view.board.tile_vertices[view.robber_tile]:
            income[current_robber.number, RESOURCES.index(current_robber.resource)] -= b.level
    hold = _return_hands(view, np.asarray(view.hand), income, turns)
    sell = _return_hands(view, np.asarray(view.hand) + net, income, turns)
    our_gain = np.mean(own.evaluate(sell) - own.evaluate(hold))
    buyers = np.array(plausible)
    their_gain = np.mean(other.evaluate(buyers - net) - other.evaluate(buyers))
    newly_winning = np.mean(other.can_win(buyers - net) & ~other.can_win(buyers))
    # An off-turn seller competes with three opponents; an active buyer can spend first.
    weight = pressure
    if actor.victory_points >= leaders and actor.victory_points >= 6:
        weight *= 2
    if actor.victory_points >= view.rules.victory_points - 2:
        weight = max(weight, 0.85)
    balance = our_gain - weight * max(0.0, their_gain) - 3 * newly_winning
    if abs(balance) < 0.025:
        return baseline
    return (
        accept if balance > 0 else next(a for a in view.legal_actions if a.kind == "REJECT_TRADE")
    )


class ReturnSeller(DynamicTradePolicy):
    trade_identity = "next-turn-seller"
    pressure = 0.26

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def act(self, view):
        baseline = self.stock.act(view)
        selected = price_reply(view, baseline, self.pressure)
        if selected != baseline:
            self.research_changes[f"seller_to_{selected.kind}"] += 1
        return selected


class LiquidSeller(ReturnSeller):
    trade_identity = "next-turn-liquid-seller"
    pressure = 0.10
