"""Track feasible bank stock using only attached, player-visible evidence."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from time import monotonic

from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import RESOURCES, ZERO, ResourceVector, resource_vector
from .canvas_board import CanvasPosition
from .canvas_ledger import CanvasLedger, _opening_bank
from .logs import LogHistory, LogSnapshot
from .semantics import _parts, _resources, project_row

_FULL_BANK = (19,) * len(RESOURCES)
_TOTAL_RESOURCES = sum(_FULL_BANK)
_FULL_DECK = 25
# Two copies each of Year of Plenty, Monopoly, and Road Building. Knights
# already have a public counter. Victory-point cards stay in the hand.
_OTHER_DEVELOPMENT = 6
_RECONCILE_SECONDS = 2.0


@dataclass(frozen=True)
class BankBelief:
    """Feasible compositions satisfy these bounds and sum to `sum(estimate)`."""

    lower: ResourceVector
    upper: ResourceVector
    estimate: ResourceVector

    @property
    def exact(self) -> bool:
        return self.lower == self.upper


@dataclass(frozen=True)
class DeckBelief:
    lower: int
    upper: int
    estimate: int


def _constrain(total, lower, upper, preferred) -> BankBelief | None:
    if any(lo > hi for lo, hi in zip(lower, upper, strict=True)):
        return None
    low_total, high_total = sum(lower), sum(upper)
    if not low_total <= total <= high_total:
        return None
    bounds = tuple(zip(lower, upper, strict=True))
    lower = resource_vector(max(lo, total - high_total + hi) for lo, hi in bounds)
    upper = resource_vector(min(hi, total - low_total + lo) for lo, hi in bounds)
    estimate = [
        min(hi, max(lo, want)) for lo, hi, want in zip(lower, upper, preferred, strict=True)
    ]
    adjustment = total - sum(estimate)
    step = 1 if adjustment > 0 else -1
    for _ in range(abs(adjustment)):
        index = min(
            (i for i, count in enumerate(estimate) if lower[i] <= count + step <= upper[i]),
            key=lambda i: step * (estimate[i] - preferred[i]),
        )
        estimate[index] += step
    return BankBelief(lower, upper, resource_vector(estimate))


def _bank_prior(ledger: CanvasLedger, opening: bool) -> BankBelief:
    if ledger.bank_visible:
        return BankBelief(ledger.bank, ledger.bank, ledger.bank)
    displayed = ledger.displayed_bank or (None,) * len(RESOURCES)
    lower = tuple(0 if count is None else count for count in displayed)
    upper = tuple(
        supply - held if count is None else count
        for count, held, supply in zip(displayed, ledger.hand or ZERO, _FULL_BANK, strict=True)
    )
    total = sum(ledger.bank)
    if (
        opening
        and (initial := _opening_bank(ledger.feed, _TOTAL_RESOURCES - total)) is not None
        and all(lo <= n <= hi for lo, n, hi in zip(lower, initial, upper, strict=True))
    ):
        return BankBelief(initial, initial, initial)
    prior = _constrain(total, lower, upper, ledger.bank)
    if prior is None:
        # A public counter and the guest wallet can update in different frames.
        # In that case the adapter's original estimate is still available.
        prior = BankBelief(ZERO, _FULL_BANK, ledger.bank)
    return prior


def _deck_prior(ledger, opening) -> DeckBelief:
    if ledger.deck_visible or opening:
        return DeckBelief(ledger.deck, ledger.deck, ledger.deck)
    upper = _FULL_DECK - sum(player.development + player.army for player in ledger.players)
    return DeckBelief(max(0, upper - _OTHER_DEVELOPMENT), upper, upper)


@dataclass(frozen=True)
class _Frame:
    ledger: CanvasLedger
    position: CanvasPosition
    opening: bool


@dataclass(frozen=True)
class _Flow:
    delta: tuple[int, ...]
    unknown_returns: int
    unknown_draws: int
    purchases: int
    other_plays: int


def _flow(before: LogSnapshot, after: LogSnapshot) -> _Flow | None:
    history = LogHistory()
    history.ingest(before)
    try:
        update = history.ingest(after)
    except ValueError:
        return None
    if update.status not in ("overlap", "unchanged"):
        return None
    delta = list(ZERO)
    unknown_returns = unknown_draws = purchases = other_plays = 0
    for row in update.new_rows:
        event = project_row(row, ()).candidate
        give = receive = None
        if event is not None:
            give, receive = event.give, event.receive
        else:
            parts = _parts(row)
            if not parts or not isinstance(label := parts[0], str):
                continue
            if label.endswith(" discarded"):
                give, _ = _resources(parts[1:])
            elif discard := re.fullmatch(r".+ discarded ([1-9][0-9]?) cards?", label):
                if len(parts) == 1:
                    unknown_returns += int(discard[1])
            elif (
                label.endswith(" bought") and len(parts) == 2
                and getattr(parts[1], "category", None) == "development_card"
            ):
                purchases += 1
            elif (
                (played := re.fullmatch(r".+ used (Year of Plenty|Monopoly|Road Building)", label))
                and len(parts) == 2 and getattr(parts[1], "value", None) == played[1]
            ):
                other_plays += 1
        if give is not None:
            unknown_returns += give.unknown_count
            for i, amount in enumerate(give.known):
                delta[i] += amount
        if receive is not None:
            unknown_draws += receive.unknown_count
            for i, amount in enumerate(receive.known):
                delta[i] -= amount
    return _Flow(tuple(delta), unknown_returns, unknown_draws, purchases, other_plays)


def _construction(before: _Frame, after: _Frame) -> tuple[tuple[int, ...], int] | None:
    old, new = before.position, after.position
    old_sites = {(vertex, color): level for vertex, color, level in old.buildings}
    new_sites = {(vertex, color): level for vertex, color, level in new.buildings}
    if any(new_sites.get(site, 0) < level for site, level in old_sites.items()):
        return None
    if not set(old.roads) <= set(new.roads):
        return None
    cities = sum(level == 2 for level in new_sites.values()) - sum(
        level == 2 for level in old_sites.values()
    )
    settlements = len(new_sites) - len(old_sites)
    roads = len(new.roads) - len(old.roads)
    granted = list(ZERO)
    if before.opening:
        old_counts = Counter(color for _, color in old_sites)
        old_roads = Counter(color for _, color in old.roads)
        new_roads = Counter(color for _, color in new.roads)
        for color in (player.color for player in before.ledger.players):
            placed = [
                vertex for vertex, owner in new_sites.keys() - old_sites.keys() if owner == color
            ]
            opening_sites = min(len(placed), max(0, 2 - old_counts[color]))
            settlements -= opening_sites
            roads -= min(new_roads[color] - old_roads[color], max(0, 2 - old_roads[color]))
            if opening_sites and old_counts[color] + opening_sites == 2:
                if len(placed) != 1:
                    # After missing multiple placements the board cannot say which came second.
                    return None
                for tile in new.board.tiles:
                    if tile.resource in RESOURCES and placed[0] in new.board.tile_vertices[tile.id]:
                        granted[RESOURCES.index(tile.resource)] += 1
    settlement_cost = PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"]
    city_cost = PUBLIC_BUILD_COSTS["BUILD_CITY"]
    return tuple(
        settlements * settlement + cities * city - draw
        for settlement, city, draw in zip(settlement_cost, city_cost, granted, strict=True)
    ), roads


def _advance_bank(before, after, belief, prior, flow):
    if flow is None:
        if not (before.opening and after.opening):
            return None
        flow = _Flow(ZERO, 0, 0, 0, 0)
    construction = _construction(before, after)
    if construction is None:
        return None
    build_delta, roads = construction
    purchase_cost = PUBLIC_BUILD_COSTS["BUY_DEVELOPMENT_CARD"]
    known = tuple(
        built + logged + flow.purchases * cost
        for built, logged, cost in zip(build_delta, flow.delta, purchase_cost, strict=True)
    )
    total = sum(prior.estimate)
    unexplained = total - sum(belief.estimate) - sum(known) - flow.unknown_returns + flow.unknown_draws
    paid_roads, remainder = divmod(unexplained, sum(PUBLIC_BUILD_COSTS["BUILD_ROAD"]))
    if remainder or not 0 <= paid_roads <= roads:
        return None
    delta = tuple(
        change + paid_roads * spent for change, spent in zip(
            known, PUBLIC_BUILD_COSTS["BUILD_ROAD"], strict=True
        )
    )
    lower = tuple(
        max(observed, old + change - flow.unknown_draws)
        for observed, old, change in zip(prior.lower, belief.lower, delta, strict=True)
    )
    upper = tuple(
        min(observed, old + change + flow.unknown_returns)
        for observed, old, change in zip(prior.upper, belief.upper, delta, strict=True)
    )
    preferred = tuple(old + change for old, change in zip(belief.estimate, delta, strict=True))
    return _constrain(total, lower, upper, preferred)


def _minimum_purchases(before: _Frame, after: _Frame) -> int:
    old = {player.color: player.development + player.army for player in before.ledger.players}
    return sum(
        max(0, player.development + player.army - old[player.color]) for player in after.ledger.players
    )


def _advance_deck(before, after, belief, prior, flow):
    public_delta = sum(player.development + player.army for player in after.ledger.players) - sum(
        player.development + player.army for player in before.ledger.players
    )
    if (
        flow is not None
        and flow.purchases >= _minimum_purchases(before, after)
        and flow.purchases - flow.other_plays == public_delta
    ):
        lower = max(prior.lower, belief.lower - flow.purchases)
        upper = min(prior.upper, belief.upper - flow.purchases)
        if lower <= upper:
            return DeckBelief(lower, upper, min(upper, max(lower, belief.estimate - flow.purchases)))
    return None


class StockTracker:
    """Update both beliefs from successive rendered frames, with a bounded retry for late evidence."""

    def __init__(self):
        self.bank: BankBelief | None = None
        self.deck: DeckBelief | None = None
        self._bank_anchor = self._deck_anchor = None
        self._bank_unsettled = self._deck_unsettled = None

    def observe(self, ledger: CanvasLedger, position: CanvasPosition, *, opening: bool) -> CanvasLedger:
        now = monotonic()
        current = _Frame(ledger, position, opening)
        bank = _bank_prior(ledger, opening)
        deck = _deck_prior(ledger, opening)
        if self._bank_anchor is not None and not bank.exact:
            before, belief = self._bank_anchor
            predicted = _advance_bank(
                before, current, belief, bank, _flow(before.ledger.feed, ledger.feed),
            )
            if predicted is None:
                # Reuse the old estimate as a preference, with support determined
                # by the current hard evidence. Keep the anchor briefly for late log rows.
                bank = _constrain(sum(bank.estimate), bank.lower, bank.upper, belief.estimate) or bank
                if self._bank_unsettled is None:
                    self._bank_unsettled = now
            else:
                bank = predicted
                self._bank_unsettled = None
        else:
            self._bank_unsettled = None
        if self._bank_unsettled is None or now - self._bank_unsettled >= _RECONCILE_SECONDS:
            self._bank_anchor = current, bank
            self._bank_unsettled = None

        if self._deck_anchor is not None and deck.lower != deck.upper:
            before, belief = self._deck_anchor
            predicted = _advance_deck(
                before, current, belief, deck, _flow(before.ledger.feed, ledger.feed),
            )
            if predicted is None:
                upper = min(deck.upper, belief.upper - _minimum_purchases(before, current))
                if deck.lower <= upper:
                    deck = DeckBelief(deck.lower, upper, upper)
                if self._deck_unsettled is None:
                    self._deck_unsettled = now
            else:
                deck = predicted
                self._deck_unsettled = None
        else:
            self._deck_unsettled = None
        if self._deck_unsettled is None or now - self._deck_unsettled >= _RECONCILE_SECONDS:
            self._deck_anchor = current, deck
            self._deck_unsettled = None
        self.bank, self.deck = bank, deck
        return replace(ledger, bank=bank.estimate, deck=deck.estimate)
