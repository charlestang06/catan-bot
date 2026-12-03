"""Apply either price rule to the same gate, safe offers, and ordinary frozen policy."""
from collections import Counter
from dataclasses import dataclass

import numpy as np
from learned_trade import (
    EXPANSION, HumanChoiceRanker, build_kinds, can_propose_goal_trade, design,
    hand_after_trade, offer_key, rival_can_pay_safely, spend_options,
)


def safe_menu(view):
    # These conditions mirror HumanChoiceRanker.fallback. The original evaluates
    # the pure, per-offer rival veto lazily in descending score order.
    if sum(view.hand) < 2 or not can_propose_goal_trade(view):
        return [], None
    options = spend_options(view)
    before = build_kinds(view.hand, options)
    needed = EXPANSION.intersection(options) - before
    for action in view.legal_actions:
        if action.kind == "MARITIME_TRADE":
            bank_hand = hand_after_trade(view.hand, action.give, action.receive)
            needed -= build_kinds(bank_hand, options)
    if not needed:
        return [], None
    offers, features = design(view, options=options, allowed=needed)
    safe = [i for i, offer in enumerate(offers) if rival_can_pay_safely(view, offer)]
    return [offers[i] for i in safe], features[safe]


@dataclass
class Entry:
    view: object
    offer: object
    menu_count: int
    by_size: dict


class ComparisonRanker:
    def __init__(self, mode, masses):
        if mode not in ("learned", "size_prior"):
            raise ValueError(mode)
        self.mode = mode
        self.masses = masses
        self.frozen = HumanChoiceRanker.load()
        self.weights = np.asarray(self.frozen.weights)
        self.entries = {}

    def fallback(self, view):
        offers, features = safe_menu(view)
        sizes = [sum(offer.give) for offer in offers]
        counts = Counter(sizes)
        chosen = None
        if offers:
            if self.mode == "learned":
                scores = features @ self.weights
            else:
                scores = [self.masses[size] / counts[size] for size in sizes]
            # design() enumerates in the frozen price/resource/clockwise order.
            chosen = offers[int(np.argmax(scores))]
        turn = view.context.turn_number
        if turn in self.entries:
            raise ValueError(f"multiple fallback decisions on turn {turn}")
        self.entries[turn] = Entry(view, chosen, len(offers), dict(counts))
        return chosen

    def verify_frozen(self):
        """Replay outside the proposal timer, on every actual fallback view."""
        for entry in self.entries.values():
            native = self.frozen.fallback(entry.view)
            if (native is None) != (entry.offer is None):
                raise ValueError("altered incidence of a frozen fallback")
            if self.mode == "learned" and native and offer_key(native) != offer_key(entry.offer):
                raise ValueError("learned price differs from shipped candidate")
