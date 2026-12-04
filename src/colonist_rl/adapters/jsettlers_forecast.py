"""One seated Practice client's joint hand ledger over its ordered native messages."""

from dataclasses import replace

from ..beliefs import BeliefInconsistency
from ..contracts import RESOURCES, ZERO, HandPosterior
from ..hand_forecast import ForecastLedger
from ..opponents import public_recipe_goals


class NativeHandForecast:
    def __init__(self):
        self.end = 0
        self.ledger = None
        self.resyncs = 0

    @staticmethod
    def _empty(view):
        return ForecastLedger(
            known_hands={p.player_id: ZERO for p in view.players},
            seed=view.player_id,
            disclosure=True,
            strategic=True,
            behavior=True,
        )

    def _snapshot(self, view, totals, own):
        """Recover from a gap using only this client's public lower bounds and own hand."""
        ledger = self._empty(view)
        native = {b.player_id: b for b in view.beliefs}
        bounds = tuple(
            (own, own) if p == view.player_id else (native[p].lower, native[p].upper)
            for p in ledger.player_ids
        )
        # A fully known initial state retains conservation across hidden steals.
        global_hand = None
        if all(lo == hi for lo, hi in bounds):
            global_hand = tuple(map(sum, zip(*(lo for lo, _ in bounds))))
        ledger._commit(
            (), (), bounds, tuple(totals[p] for p in ledger.player_ids), global_hand, False
        )
        self.ledger = ledger
        self.resyncs += 1

    def _observe(self, row, seats, goals):
        ledger = self.ledger
        kind = row[0]
        if kind == "resync":
            raise BeliefInconsistency("unclassified native resource transition")
        p = seats[row[1]]
        if kind == "delta":
            ledger.apply_delta(p, row[2])
        elif kind == "steal":
            resource = RESOURCES[row[3]] if row[3] >= 0 else None
            ledger.random_draw(p, seats[row[2]], resource)
        elif kind == "discard":
            for _ in range(row[2]):
                ledger.hidden_discard(p, 1, goals(p))
        elif kind == "offer":
            ledger.offer(p, tuple(row[2]), tuple(row[3]), goals(p))
        elif kind == "reply":
            ledger.reply(p, tuple(row[2]), tuple(row[3]), row[4], goals(p))
        else:
            raise ValueError("unsupported Practice resource receipt")

    def attach(self, view, seats, packet):
        if packet is None:
            # Older clients can resume with the public bounds once a complete packet arrives.
            self.ledger = None
            return view
        start, end, real_hand, rows = packet
        if not 0 <= start <= end or len(rows) != end - start:
            raise ValueError("invalid Practice resource receipt interval")
        own = tuple(real_hand)
        totals = {p.player_id: p.resource_count for p in view.players}
        totals[view.player_id] = sum(own)
        if end < self.end:
            return view
        goals_cache = {}

        def goals(p):
            if p not in goals_cache:
                goals_cache[p] = public_recipe_goals(view.players, view.buildings, p)
            return goals_cache[p]

        try:
            if self.ledger is None and start == 0:
                self.end = 0
                self.ledger = self._empty(view)
            if self.ledger is None or start > self.end:
                raise BeliefInconsistency("missing native history")
            for row in rows[self.end - start :]:
                self._observe(row, seats, goals)
            self.ledger.reconcile(totals, view.player_id, own)
            for b in view.beliefs:
                if b.player_id != view.player_id:
                    lo, _ = self.ledger._bounds[self.ledger._index(b.player_id)]
                    if any(a < floor for a, floor in zip(lo, b.lower)):
                        self.ledger.require(b.player_id, b.lower)
        except (BeliefInconsistency, KeyError):
            self._snapshot(view, totals, own)
        self.end = end
        # Native discard menus successively remove hypothetical own cards locally.
        # Only committed cards belong in the persistent ledger.
        if own != view.hand:
            return view
        ledger = self.ledger
        posterior = HandPosterior(ledger.player_ids, ledger._states, ledger.weights)
        return replace(view, hand_posterior=posterior)
