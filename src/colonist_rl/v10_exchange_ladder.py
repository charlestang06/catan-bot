"""Try a premium price when a seller can pay, and use remaining invitations to make deals."""

from collections import Counter
from itertools import combinations_with_replacement

import numpy as np

from .dynamic_market import QuoteRequest
from .dynamic_play import _can_shop
from .dynamic_trade_policy import DynamicTradePolicy, _public_hands, _Purchases
from .planner.road_plan_value import board_production, maritime_ratios

# Terms are built from Python ints because QuoteRequest also serves native clients.
_TERMS = tuple(
    (tuple(int(r == give) for r in range(5)), tuple((a, b).count(r) for r in range(5)))
    for give in range(5)
    for a, b in combinations_with_replacement(range(5), 2)
    if give not in (a, b)
)
_GIVE, _GET = (np.asarray(rows) for rows in zip(*_TERMS, strict=True))


def _value_goods(view, seat, hand):
    """Give scarce, useful cards a premium while discarding has diminishing returns."""
    board = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == seat]
    pips = sum((board.pips[b.vertex] * b.level for b in homes), start=np.zeros(5))
    ratios = maritime_ratios(board.ports, [b.vertex for b in homes])
    useful = np.array([0.95, 0.95, 1.03, 1.3, 1.23])
    marginal = 0.42 + useful * 2.1 / (2.5 + pips) + 0.16 * (4 / ratios - 1)
    # A spare card has some export value even after today's build is fully funded.
    return (marginal * (np.minimum(hand, 2) + 0.55 * np.clip(hand - 2, 0, 2) + 0.35 * np.maximum(hand - 4, 0))).sum(axis=-1)


def _sale(view, history, base, *, selector=None):
    hand = np.asarray(view.hand)
    can_give = (_GIVE <= hand).all(axis=1)
    if not can_give.any():
        return None
    row = np.flatnonzero(can_give)
    gives, gets = _GIVE[row], _GET[row]
    after = hand - gives + gets
    buyer = _Purchases(view, view.player_id)
    benefit = (buyer.evaluate(after) - buyer.evaluate(hand) +
               0.40 * (_value_goods(view, view.player_id, after) - _value_goods(view, view.player_id, hand)))
    if base is not None:
        direct = hand - base.give + base.receive
        benchmark = buyer.evaluate(direct) - buyer.evaluate(hand)
        reserve = 0.12 + max(0, benchmark) * (0.33 if history.remaining > 1 else 0.75)
    else:
        reserve = 0.065
    players = {p.player_id: p for p in view.players}
    own = players[view.player_id]
    all_probs, all_utilities, caps = {}, {}, {}
    for seat in view.context.eligible_partners:
        rivals = _public_hands(view, seat)
        if not len(rivals):
            continue
        can_pay = (rivals[None, :, :] >= gets[:, None, :]).all(axis=2)
        if not can_pay.any():
            continue
        other = _Purchases(view, seat)
        their_after = np.maximum(0, rivals + (gives - gets)[:, None, :])
        gain = other.evaluate(their_after) - other.evaluate(rivals)
        tradeoff = float(np.clip(np.exp(0.35 * (own.victory_points - players[seat].victory_points)) / 3, 0.1, 1))
        p = can_pay / (1 + np.exp(np.clip(-12 * (gain - 0.18 * tradeoff), -40, 40)))
        odds = p.mean(axis=1)
        cost = (p * np.maximum(gain, 0)).sum(axis=1) / np.maximum(p.sum(axis=1), 1.e-8)
        utility = benefit - min(1.0, 1.0 / (9 * tradeoff)) * cost
        gives_win = (other.can_win(their_after) & ~other.can_win(rivals) & can_pay).any(axis=1)
        for i, j in enumerate(row):
            g, r = _TERMS[j]
            if (seat, g, r) in history.attempted or (seat, g, r) in history.declined:
                odds[i] = 0
        odds = np.where(gives_win | (utility < 0.06), 0.0, odds)
        all_probs[seat] = odds
        all_utilities[seat] = utility
        if selector is not None:
            caps[seat] = can_pay.mean(axis=1)
    if not all_probs:
        return None
    if selector is not None:
        return selector(row, all_probs, all_utilities, caps, reserve, history)
    return _select_premium(row, all_probs, all_utilities, reserve, history)


def _select_premium(row, all_probs, all_utilities, reserve, history, priority=None):
    expected = np.zeros(len(row))
    for seat, odds in all_probs.items():
        expected += np.maximum(0, odds * all_utilities[seat] - 0.02)
    # Two sellers in an audience cannot both fill a single offer.
    fill = 1 - np.prod([1 - p for p in all_probs.values()], axis=0)
    expected *= fill / np.maximum(np.sum(list(all_probs.values()), axis=0), 1e-8)
    if history.settled:
        for i, j in enumerate(row):
            give, receive = _TERMS[j]
            if any(receive == t.give and give == t.receive for t in history.settled):
                expected[i] = 0
    chosen = int(expected.argmax())
    if expected[chosen] <= reserve:
        return None
    seats = [s for s in all_probs if all_probs[s][chosen] * all_utilities[s][chosen] > 0.02]
    seats.sort(key=lambda s: -(all_utilities[s][chosen] + (priority[s] if priority else 0)))
    return QuoteRequest(tuple(seats), *_TERMS[row[chosen]]) if seats else None


class ExchangeLadder(DynamicTradePolicy):
    trade_identity = "multi-offer-premium-ladder"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    _premium = staticmethod(_sale)

    def propose_quote(self, view, history):
        base = super().propose_quote(view, history)
        if not history.remaining or not _can_shop(view):
            return base
        if base is None and self._has_finish(view):
            return base
        if base is not None and history.remaining == 1:
            return base
        offer = self._premium(view, history, base)
        if offer is None or offer == base:
            return base
        self.research_changes["premium_sale"] += 1
        return offer
