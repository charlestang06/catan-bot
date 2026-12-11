"""Track feasible bank stock using only attached, player-visible evidence."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from time import monotonic

from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import RESOURCES, ZERO, ResourceVector, resource_vector
from .canvas_board import CanvasPosition
from .canvas_development import CARD_TITLES
from .canvas_ledger import CanvasLedger, _opening_bank
from .logs import LogHistory, LogSnapshot
from .semantics import _parts, _resources, project_row

_FULL_BANK = (19,) * len(RESOURCES)
_TOTAL_RESOURCES = sum(_FULL_BANK)
_FULL_DECK = 25
# Two copies each of Year of Plenty, Monopoly, and Road Building. Knights
# already have a public counter. Victory-point cards stay in the hand.
_OTHER_DEVELOPMENT = 6
_OTHER_TITLES = frozenset(CARD_TITLES.values()) - {"Knight"}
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


def _deck_prior(ledger, opening, known_other_plays) -> DeckBelief:
    if ledger.deck_visible or opening:
        return DeckBelief(ledger.deck, ledger.deck, ledger.deck)
    upper = _FULL_DECK - sum(player.development + player.army for player in ledger.players)
    lower = max(0, upper - _OTHER_DEVELOPMENT)
    # The card counter can lag behind the public play receipt by one frame.
    upper = max(lower, upper - known_other_plays)
    return DeckBelief(lower, upper, upper)


def _account_for_incoming_offer(ledger, bank):
    if ledger.bank_visible or ledger.prompt != "Answer Trade" or ledger.hand is None:
        return bank
    guest = next(player for player in ledger.players if player.guest)
    offers = [
        offer for offer in ledger.offers
        if offer.recipient == guest.color and offer.exact
        and any(asset == "icon_x" for asset, _ in offer.replies)
        and not any(color == guest.color for color, _ in offer.responses)
    ]
    if len(offers) != 1:
        return bank
    (offer,) = offers
    proposer = next((player for player in ledger.players if player.color == offer.proposer), None)
    if proposer is None or proposer.guest or sum(offer.give) > proposer.cards:
        return bank
    funded_upper = tuple(
        supply - held - offered
        for supply, held, offered in zip(_FULL_BANK, ledger.hand, offer.give, strict=True)
    )

    def funded(bounds):
        upper = tuple(map(min, bounds.upper, funded_upper))
        return _constrain(sum(bank.estimate), bounds.lower, upper, bank.estimate)

    # A current offer can expose drift in reconstructed stock. Keep the
    # displayed counts and total when widening the inferred bounds.
    return funded(bank) or funded(_bank_prior(ledger, opening=False)) or bank


def _other_development_play(row):
    parts = _parts(row)
    if len(parts) != 2 or not isinstance(parts[0], str):
        return None
    _, marker, title = parts[0].rpartition(" used ")
    if marker and title in _OTHER_TITLES and getattr(parts[1], "value", None) == title:
        return title
    return None


def _rows_update(before, after):
    history = LogHistory()
    history.ingest(before)
    try:
        return history.ingest(after)
    except ValueError:
        return None


@dataclass(frozen=True)
class _Frame:
    ledger: CanvasLedger
    position: CanvasPosition
    opening: bool


@dataclass(frozen=True)
class _Shortage:
    remaining: int
    delta: int
    unknown_returns: int
    unknown_draws: int
    purchases: int


@dataclass(frozen=True)
class _Flow:
    delta: tuple[int, ...]
    unknown_returns: int
    unknown_draws: int
    purchases: int
    other_plays: int
    shortages: tuple[tuple[int, _Shortage], ...] = ()


def _shortage(parts):
    if len(parts) != 3 or parts[0] != "Not enough" or not isinstance(parts[2], str):
        return None
    resource = getattr(parts[1], "resource", None)
    if resource not in RESOURCES:
        return None
    match = re.fullmatch(
        r"for all players\. (\d{1,2}) (?:are|is) left, and (\d{1,2}) (?:were|was) needed\.",
        parts[2],
    )
    if match is None:
        return None
    remaining, needed = map(int, match.groups())
    index = RESOURCES.index(resource)
    if remaining < needed and remaining <= _FULL_BANK[index]:
        return index, remaining
    return None


def _flow(before: LogSnapshot, after: LogSnapshot) -> _Flow | None:
    update = _rows_update(before, after)
    if update is None or update.status not in ("overlap", "unchanged"):
        return None
    delta = list(ZERO)
    unknown_returns = unknown_draws = purchases = other_plays = 0
    shortages = {}
    for row in update.new_rows:
        event = project_row(row, ()).candidate
        give = receive = None
        if event is not None:
            give, receive = event.give, event.receive
        else:
            parts = _parts(row)
            if not parts or not isinstance(label := parts[0], str):
                continue
            if (shortage := _shortage(parts)) is not None:
                index, remaining = shortage
                shortages[index] = _Shortage(remaining, delta[index], unknown_returns, unknown_draws, purchases)
            elif label.endswith(" discarded"):
                give, _ = _resources(parts[1:])
            elif label.endswith(" took from bank"):
                receive, _ = _resources(parts[1:])
            elif discard := re.fullmatch(r".+ discarded ([1-9][0-9]?) cards?", label):
                if len(parts) == 1:
                    unknown_returns += int(discard[1])
            elif (
                label.endswith(" bought") and len(parts) == 2
                and getattr(parts[1], "category", None) == "development_card"
            ):
                purchases += 1
            elif _other_development_play(row) is not None:
                other_plays += 1
        if give is not None:
            unknown_returns += give.unknown_count
            for i, amount in enumerate(give.known):
                delta[i] += amount
        if receive is not None:
            unknown_draws += receive.unknown_count
            for i, amount in enumerate(receive.known):
                delta[i] -= amount
    return _Flow(tuple(delta), unknown_returns, unknown_draws, purchases, other_plays, tuple(shortages.items()))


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
    lower = [
        max(observed, old + change - flow.unknown_draws)
        for observed, old, change in zip(prior.lower, belief.lower, delta, strict=True)
    ]
    upper = [
        min(observed, old + change + flow.unknown_returns)
        for observed, old, change in zip(prior.upper, belief.upper, delta, strict=True)
    ]
    preferred = [old + change for old, change in zip(belief.estimate, delta, strict=True)]
    shortage_lower, shortage_upper = list(prior.lower), list(prior.upper)
    for i, snapshot in flow.shortages:
        count = snapshot.remaining + flow.delta[i] - snapshot.delta
        count += (flow.purchases - snapshot.purchases) * purchase_cost[i]
        # The board diff gives the cost but cannot order construction against the log row.
        unordered = build_delta[i] + paid_roads * PUBLIC_BUILD_COSTS["BUILD_ROAD"][i]
        low = count - (flow.unknown_draws - snapshot.unknown_draws) + min(0, unordered)
        high = count + (flow.unknown_returns - snapshot.unknown_returns) + max(0, unordered)
        lower[i] = shortage_lower[i] = max(prior.lower[i], low)
        upper[i] = shortage_upper[i] = min(prior.upper[i], high)
        preferred[i] = count
    predicted = _constrain(total, lower, upper, preferred)
    if predicted is None and flow.shortages:
        return _constrain(total, shortage_lower, shortage_upper, preferred)
    return predicted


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
        self._last_feed = None
        self._other_plays = Counter()

    def observe(self, ledger: CanvasLedger, position: CanvasPosition, *, opening: bool) -> CanvasLedger:
        now = monotonic()
        current = _Frame(ledger, position, opening)
        bank = _bank_prior(ledger, opening)
        if ledger.feed != self._last_feed:
            update = _rows_update(self._last_feed, ledger.feed) if self._last_feed is not None else None
            if update is not None and update.status in ("overlap", "unchanged"):
                self._other_plays.update(filter(None, map(_other_development_play, update.new_rows)))
            else:
                # The new window may repeat earlier plays. Keep the stronger count per type.
                self._other_plays |= Counter(filter(None, map(_other_development_play, ledger.feed.rows)))
            self._last_feed = ledger.feed
        deck = _deck_prior(ledger, opening, sum(min(count, 2) for count in self._other_plays.values()))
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
        # A funded quote constrains the current decision. It may expire before the next frame.
        bank = _account_for_incoming_offer(ledger, bank)
        self.bank, self.deck = bank, deck
        return replace(ledger, bank=bank.estimate, deck=deck.estimate)
