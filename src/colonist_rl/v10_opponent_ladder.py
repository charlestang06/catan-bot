"""Adapt the premium ladder to addressed opponents' observed settlements and refusals."""

from collections import Counter, defaultdict

import numpy as np

from .v10_exchange_ladder import ExchangeLadder, _sale, _select_premium


class OpponentLadder(ExchangeLadder):
    trade_identity = "opponent-specific-premium-ladder"

    def __init__(self, stock):
        super().__init__(stock)
        self._responses = defaultdict(Counter)
        self._pending = None
        self._seen = set()
        self._receipt_turn = None
        self._neutral = None
        self._compared = False
        self._changed_turn = None

    def _offset(self, seat):
        counts = self._responses.get(seat, {})
        sales = counts.get((True, True), 0)
        misses = counts.get((True, False), 0)
        all_sales = sales + counts.get((False, True), 0)
        all_misses = misses + counts.get((False, False), 0)
        # Four neutral observations regularize the premium and gross response rates.
        premium = (sales + 2) / (sales + misses + 4)
        overall = (all_sales + 2) / (all_sales + all_misses + 4)
        return 3.2 * (0.75 * premium + 0.25 * overall - 0.5)

    def observe_quote_receipt(self, quote, seat, *, settled):
        if self._pending is None:
            return
        version, turn, proposer, request = self._pending
        if (
            (version, turn, proposer) != (quote.version, quote.turn, quote.proposer)
            or (request.give, request.receive, request.audience)
            != (quote.give, quote.receive, quote.audience)
            or seat not in quote.audience
            or (quote.quote_id, seat) in self._seen
        ):
            return
        self._seen.add((quote.quote_id, seat))
        premium = sum(request.receive) > sum(request.give)
        self._responses[seat][premium, settled] += 1
        self.research_changes["observed_settlements" if settled else "observed_refusals"] += 1

    def _premium(self, view, history, base):
        def select(row, probs, utility, caps, reserve, history):
            self._compared = True
            neutral = _select_premium(row, probs, utility, reserve, history)
            self._neutral = neutral or base
            shifts = {seat: self._offset(seat) for seat in probs}
            if not any(shifts.values()):
                return neutral
            adjusted = {}
            for seat, odds in probs.items():
                # The original hand samples put an upper bound on the chance of an agreement.
                # Zero odds preserve the incumbent's safety gates and refused-price exclusions.
                multiplier = np.exp(shifts[seat])
                adjusted[seat] = np.minimum(
                    caps[seat], odds * multiplier / (1 + (multiplier - 1) * odds)
                )
            # When several recipients would settle, keep the incumbent utility priority except
            # for nearly equal economic values, where the established trading partner wins ties.
            priority = {seat: 0.04 * shift for seat, shift in shifts.items()}
            return _select_premium(row, adjusted, utility, reserve, history, priority)

        return _sale(view, history, base, selector=select)

    def propose_quote(self, view, history):
        self._neutral = None
        self._compared = False
        self._pending = None
        request = super().propose_quote(view, history)
        neutral = self._neutral if self._compared else request
        self._record_opportunity(view, request, neutral, history)
        if self._receipt_turn != view.context.turn_number:
            self._receipt_turn = view.context.turn_number
            self._seen.clear()
        if request is not None:
            self._pending = (
                view.context.version,
                view.context.turn_number,
                view.player_id,
                request,
            )
        return request

    def _record_opportunity(self, view, request, neutral, history):
        counts = self.research_changes
        counts["matched_quote_calls"] += 1
        if request is None and neutral is None:
            return
        counts["matched_offer_opportunities"] += 1
        if self._compared:
            counts["premium_menus"] += 1
        after = self._changed_turn is not None
        if after:
            counts["opportunities_after_first_change"] += 1
        if after and self._changed_turn == view.context.turn_number and history.remaining < 3:
            counts["followup_opportunities_on_changed_turn"] += 1
        if request == neutral:
            return
        counts["changed_opportunities"] += 1
        counts["later_changes" if after else "first_changes"] += 1
        if request is None or neutral is None:
            counts["added_offers" if neutral is None else "withheld_offers"] += 1
        else:
            if (request.give, request.receive) != (neutral.give, neutral.receive):
                counts["changed_price"] += 1
            if set(request.audience) != set(neutral.audience):
                counts["changed_audience"] += 1
            left = [seat for seat in request.audience if seat in neutral.audience]
            right = [seat for seat in neutral.audience if seat in request.audience]
            if left != right:
                counts["changed_recipient_order"] += 1
        self._changed_turn = view.context.turn_number
