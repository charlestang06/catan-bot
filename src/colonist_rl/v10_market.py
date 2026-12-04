"""Offer one card for two when the public economy supports the price."""

from collections import Counter, defaultdict
from itertools import combinations_with_replacement

import numpy as np

from .contracts import Observation
from .dynamic_market import QuoteRequest, TurnHistory
from .dynamic_play import _can_shop
from .dynamic_trade_policy import DynamicTradePolicy, _public_hands, _Purchases
from .planner.road_plan_value import board_production, maritime_ratios

# Native clients require Python integer counts in the public quote.
_TERMS = tuple(
    (tuple(int(r == give) for r in range(5)), tuple((a, b).count(r) for r in range(5)))
    for give in range(5)
    for a, b in combinations_with_replacement(range(5), 2)
    if give not in (a, b)
)
_GIVE, _GET = (np.asarray(rows) for rows in zip(*_TERMS, strict=True))


def _marginal_values(view):
    board = board_production(view.board)
    homes = [b for b in view.buildings if b.owner == view.player_id]
    pips = sum((board.pips[b.vertex] * b.level for b in homes), start=np.zeros(5))
    ratios = maritime_ratios(board.ports, [b.vertex for b in homes])
    usefulness = np.array([0.95, 0.95, 1.03, 1.3, 1.23])
    return 0.42 + usefulness * 2.1 / (2.5 + pips) + 0.16 * (4 / ratios - 1)


def _goods_value(marginal, hand):
    """Discount surplus cards, which can still fund later purchases or exports."""
    units = np.minimum(hand, 2) + 0.55 * np.clip(hand - 2, 0, 2) + 0.35 * np.maximum(hand - 4, 0)
    return (marginal * units).sum(axis=-1)


def _premium_quote(view, history, direct, forecast=None, *, shifts=None):
    hand = np.asarray(view.hand)
    rows = np.flatnonzero((_GIVE <= hand).all(axis=1))
    if not len(rows):
        return None
    give, receive = _GIVE[rows], _GET[rows]
    after = hand - give + receive
    buyer = _Purchases(view, view.player_id)
    current = buyer.evaluate(hand)
    marginal = _marginal_values(view)
    benefit = (
        buyer.evaluate(after)
        - current
        + 0.40 * (_goods_value(marginal, after) - _goods_value(marginal, hand))
    )
    threshold = 0.065
    if direct is not None:
        direct_gain = buyer.evaluate(hand - direct.give + direct.receive) - current
        # A direct quote on the last submission has already been returned by the caller.
        threshold = 0.12 + max(0, direct_gain) * 0.33

    points = {p.player_id: p.victory_points for p in view.players}
    probabilities, utilities = {}, {}
    expected = np.zeros(len(rows))
    for seat in view.context.eligible_partners:
        if forecast is None:
            samples = _public_hands(view, seat)
            weights = None
        else:
            samples, weights = forecast.marginals[seat]
        if not len(samples):
            continue
        payable = (samples[None, :, :] >= receive[:, None, :]).all(axis=2)
        if weights is not None:
            payable &= weights > 0
        if not payable.any():
            continue
        seller = _Purchases(view, seat)
        seller_after = np.maximum(0, samples + (give - receive)[:, None, :])
        gain = seller.evaluate(seller_after) - seller.evaluate(samples)
        lead = points[view.player_id] - points[seat]
        threat = float(np.clip(np.exp(0.35 * lead) / 3, 0.1, 1))
        acceptance = payable / (1 + np.exp(np.clip(-12 * (gain - 0.18 * threat), -40, 40)))
        if weights is None:
            odds = acceptance.mean(axis=1)
            conditional_mass = acceptance
        else:
            conditional_mass = acceptance * weights
            odds = conditional_mass.sum(axis=1)
        aid = (conditional_mass * np.maximum(gain, 0)).sum(axis=1) / np.maximum(
            conditional_mass.sum(axis=1), 1e-8
        )
        utility = benefit - min(1.0, 1.0 / (9 * threat)) * aid
        gives_win = (seller.can_win(seller_after) & ~seller.can_win(samples) & payable).any(axis=1)
        for i, row in enumerate(rows):
            terms = (seat, *_TERMS[row])
            if terms in history.attempted or terms in history.declined:
                odds[i] = 0
        odds = np.where(gives_win | (utility < 0.06), 0.0, odds)
        shift = shifts.get(seat, 0) if shifts else 0
        if shift:
            multiplier = np.exp(shift)
            cap = payable.mean(axis=1)
            odds = np.minimum(cap, odds * multiplier / (1 + (multiplier - 1) * odds))
        probabilities[seat] = odds
        utilities[seat] = utility
        expected += np.maximum(0, odds * utility - 0.02)

    if not probabilities:
        return None
    # Only one seller can fill a quote, even when several can pay.
    fill = 1 - np.prod([1 - p for p in probabilities.values()], axis=0)
    expected *= fill / np.maximum(np.sum(list(probabilities.values()), axis=0), 1e-8)
    inverse = {(t.receive, t.give) for t in history.settled}
    for i, row in enumerate(rows):
        if _TERMS[row] in inverse:
            expected[i] = 0
    chosen = int(expected.argmax())
    if expected[chosen] <= threshold:
        return None
    audience = [s for s in probabilities if probabilities[s][chosen] * utilities[s][chosen] > 0.02]
    if shifts:
        audience.sort(key=lambda s: -(utilities[s][chosen] + 0.04 * shifts.get(s, 0)))
    else:
        audience.sort(key=lambda s: -utilities[s][chosen])
    return QuoteRequest(tuple(audience), *_TERMS[rows[chosen]]) if audience else None


class ExchangeLadder(DynamicTradePolicy):
    trade_identity = "multi-offer-premium-ladder"

    def __init__(self, stock):
        super().__init__(stock)
        self.research_changes = Counter()

    def _premium(self, view, history, direct):
        forecast = self._forecast_hands(view, view.context.eligible_partners)
        return _premium_quote(view, history, direct, forecast)

    def propose_quote(self, view: Observation, history: TurnHistory) -> QuoteRequest | None:
        direct = super().propose_quote(view, history)
        if history.remaining <= 0 or not _can_shop(view):
            return direct
        if direct is None and self._has_finish(view):
            return None
        if direct is not None and history.remaining == 1:
            return direct
        premium = self._premium(view, history, direct)
        if premium is None or premium == direct:
            return direct
        self.research_changes["premium_sale"] += 1
        return premium


class ForecastExchangeLadder(ExchangeLadder):
    """Use observer-specific hand marginals to score both direct and premium offers."""

    trade_identity = "multi-offer-premium-ladder+forecast-hands"
    uses_hand_forecast = True


class OpponentLadder(ExchangeLadder):
    """Adjust premium offers using each seller's observed replies in this game."""

    trade_identity = "opponent-specific-premium-ladder"

    def __init__(self, stock):
        super().__init__(stock)
        self.reset_quote_memory()

    def reset_quote_memory(self):
        self._responses = defaultdict(Counter)
        self._receipt_turn = None
        self._seen = set()

    def observe_quote_receipt(self, quote, seat, *, settled):
        if seat not in quote.audience:
            return
        if self._receipt_turn != quote.turn:
            self._receipt_turn = quote.turn
            self._seen.clear()
        key = quote.quote_id, seat
        if key in self._seen:
            return
        self._seen.add(key)
        premium = sum(quote.receive) > sum(quote.give)
        self._responses[seat][premium, settled] += 1

    def _offset(self, seat):
        counts = self._responses.get(seat)
        if not counts:
            return 0
        sales = counts[True, True]
        misses = counts[True, False]
        # Four neutral observations regularize both estimates.
        premium = (sales + 2) / (sales + misses + 4)
        overall = (sales + counts[False, True] + 2) / (sum(counts.values()) + 4)
        return 3.2 * (0.75 * premium + 0.25 * overall - 0.5)

    def _premium(self, view, history, direct):
        shifts = {seat: self._offset(seat) for seat in view.context.eligible_partners}
        return _premium_quote(view, history, direct, shifts=shifts)
