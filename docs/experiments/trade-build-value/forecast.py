"""Apply the frozen championship next-spend forecast to a player's observed trade window."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json

import numpy as np

from colonist_rl.contracts import RESOURCES, Observation


PARAMETERS = Path(__file__).resolve().parents[1] / "trade-scorer-replay/tournament-spending/parameters.json"
CLASSES = ("road", "settlement", "city", "buy_dev", "no_build")
PREFIX_FEATURES = (
    "own_rolls/10", "post_setup_roads/5", "current_settlements/3", "cities/2",
    "dev_purchases/5", "turn_receipt_cards/4", "earlier_turn_builds_or_buys/2",
    "earlier_turn_exchanges/2",
)
SCALES = np.asarray([10, 5, 3, 2, 5, 4, 2, 2], dtype=float)
SPENDS = frozenset(("BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"))


class PublicPrefixTracker:
    """One focal player's chronological public history, starting at setup.

    Observe at each of the focal player's real decision entries. A gap in the
    bounded event suffix makes history unavailable; never fill unknowns with zeros.
    """
    def __init__(self):
        self.player_id = None
        self.version = -1
        self.complete = True
        self.setup_roads = 0
        self.rolls = self.purchases = 0
        self.turn_receipts = self.turn_spends = self.turn_exchanges = 0

    def observe(self, view: Observation) -> None:
        if self.player_id is None:
            self.player_id = view.player_id
        if view.player_id != self.player_id:
            raise ValueError("one tracker is required per player")
        version = view.context.version
        if version < self.version:
            raise ValueError("one chronological tracker is required per game")
        if version == self.version:
            return
        previous = self.version
        self.version = version
        events = view.events
        if not self.complete:
            return
        # A native decision can generate multiple rows at one sequence number.
        # Strict overlap at the left boundary protects against a clipped group.
        if ((len(events) >= 64 and events[0].sequence > previous)
                or (previous < 0 and version > 0 and (not events or events[0].sequence != 1))):
            self.complete = False
            return
        first = len(events)
        while first and events[first-1].sequence > previous:
            first -= 1
        seen_action = -1
        for i in range(first, len(events)):
            event = events[i]
            if self.setup_roads < 8:
                # Native setup emits settlement and road kinds, including the
                # resource grant on the settlement. Normal play starts at road 8.
                if event.kind == "BUILD_ROAD" and event.sequence != seen_action:
                    self.setup_roads += 1
                seen_action = event.sequence
                continue
            if event.kind == "DICE_ROLL" and event.actor == self.player_id:
                self.rolls += 1
            if (event.kind in ("ROLL", "PLAY_YEAR_OF_PLENTY")
                    and event.recipient == self.player_id):
                self.turn_receipts += sum(event.receive)
            # DICE_ROLL and resource payout rows can share an action sequence.
            # Repeated trade rows report the same accepted transaction's two legs.
            if event.sequence == seen_action:
                continue
            seen_action = event.sequence
            if event.kind == "END_TURN":
                self.turn_receipts = self.turn_spends = self.turn_exchanges = 0
            elif event.kind in SPENDS and event.actor == self.player_id:
                self.turn_spends += 1
                self.purchases += int(event.kind == "BUY_DEVELOPMENT_CARD")
            elif event.kind in ("MARITIME_TRADE", "DOMESTIC_TRADE"):
                self.turn_exchanges += 1

    def prefix(self, view: Observation) -> tuple[int, ...] | None:
        self.observe(view)
        if (not self.complete or self.setup_roads != 8 or not view.context.has_rolled
                or view.player_id != view.context.turn_owner or view.player_id != view.context.actor):
            return None
        roads = sum(r.owner == self.player_id for r in view.roads)
        levels = [b.level for b in view.buildings if b.owner == self.player_id]
        return (self.rolls, roads - 2, levels.count(1), levels.count(2), self.purchases,
                self.turn_receipts, self.turn_spends, self.turn_exchanges)


@lru_cache(maxsize=1)
def _parameters():
    frozen = PARAMETERS.read_bytes()
    if sha256(frozen).hexdigest() != "684b19c782018ecfaf2add585dda93288fa5563608a8a1cc4579c6ca8eb0fdb0":
        raise ValueError("championship model differs from its development fit")
    record = json.loads(frozen)
    names = ["intercept", *(f"{side}_{r.lower()}" for side in ("out", "in") for r in RESOURCES)]
    if (tuple(record["classes"]) != CLASSES or record["terms"]["features"] != names
            or record["terms_and_prefix"]["features"] != names + list(PREFIX_FEATURES)):
        raise ValueError("championship model feature order mismatch")
    return (np.asarray(record["class_prior"]), np.asarray(record["terms"]["weights"]),
            np.asarray(record["terms_and_prefix"]["weights"]))


def probabilities_from_prefix(terms, mode, prefix=None):
    """Score (outgoing, incoming) basket pairs from the active player's perspective."""
    prior, simple, full = _parameters()
    baskets = np.asarray(terms, dtype=float).reshape((-1, 10))
    if mode == "prior":
        return np.tile(prior, (len(baskets), 1))
    if mode not in ("terms", "history"):
        raise ValueError(f"unknown forecast mode {mode!r}")
    if mode == "history" and prefix is not None:
        values = np.asarray(prefix, dtype=float)
        if values.shape != (8,) or np.any(values < 0):
            raise ValueError(f"invalid public prefix {prefix!r}")
        intercept = full[0] + (values / SCALES) @ full[11:]
        logits = intercept + baskets @ full[1:11]
    else:
        logits = simple[0] + baskets @ simple[1:]
    mass = np.exp(logits - logits.max(axis=1, keepdims=True))
    return mass / mass.sum(axis=1, keepdims=True)


def forecast_probabilities(view, terms, mode, *, tracker=None):
    """Use terms-only probabilities when the complete history cannot be certified."""
    if mode == "history":
        if tracker is None:
            tracker = PublicPrefixTracker()
        return probabilities_from_prefix(terms, mode, tracker.prefix(view))
    return probabilities_from_prefix(terms, mode)
