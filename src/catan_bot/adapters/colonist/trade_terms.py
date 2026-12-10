"""Preserve open-ended prices at the Colonist input boundary."""

import re
from dataclasses import dataclass

from ...contracts import RESOURCES, ZERO, ResourceVector
from .logs import LogHistory, LogToken
from .semantics import _parts, _resources

# The feed can also contain a face-down card for undisclosed resources. Only
# an explicit Any Resource label identifies a wildcard in that channel.
_WILDCARD_LABEL = re.compile(r"(?:(?P<count>[1-9][0-9]?) )?(?:\?|any resource(?: cards?)?|wildcards?)")


@dataclass(frozen=True)
class TradeBasket:
    known: ResourceVector
    wildcards: int = 0

    @property
    def exact(self):
        return self.wildcards == 0

    def matches(self, cards: ResourceVector):
        """Check a concrete basket supplied by the UI against the open terms."""
        return (
            all(actual >= fixed for actual, fixed in zip(cards, self.known, strict=True))
            and sum(cards) == sum(self.known) + self.wildcards
        )


@dataclass(frozen=True)
class TradePost:
    proposer: str
    recipient: str | None
    give: TradeBasket
    receive: TradeBasket

    @property
    def exact(self):
        return self.give.exact and self.receive.exact


def _feed_basket(parts):
    cards = []
    wildcards = 0
    for part in parts:
        label = part.value if isinstance(part, LogToken) and part.kind == "icon" else part
        wildcard = _WILDCARD_LABEL.fullmatch(" ".join(label.casefold().split())) if isinstance(label, str) else None
        if wildcard:
            wildcards += int(wildcard["count"] or 1)
        elif isinstance(part, LogToken):
            cards.append(part)
        else:
            return None
    if not cards:
        if 0 < wildcards <= 19 * len(RESOURCES):
            return TradeBasket(ZERO, wildcards)
        return None
    evidence, _ = _resources(cards)
    if evidence is None or evidence.unknown_count or max(evidence.known) > 19:
        return None
    if sum(evidence.known) + wildcards > 19 * len(RESOURCES):
        return None
    return TradeBasket(evidence.known, wildcards)


def _price_sides(parts):
    sides = [[]]
    for part in parts:
        separator = re.fullmatch(r"(?:(.*?) )?for(?: (.*))?", part) if isinstance(part, str) else None
        if separator is None:
            sides[-1].append(part)
            continue
        if len(sides) != 1:
            return None
        before, after = separator.groups()
        if before:
            sides[-1].append(before)
        sides.append([after] if after else [])
    return sides if len(sides) == 2 else None


def trade_posts(before, after):
    """Read fresh offers and directed counters with their price still unresolved."""
    history = LogHistory()
    history.ingest(before)
    posts = []
    for row in history.ingest(after).new_rows:
        parts = _parts(row)
        if not parts or not isinstance(parts[0], str):
            continue
        author = re.match(r"(.+?) wants to give(?: |$)", parts[0])
        counter = re.match(r"(.+?) proposed counter offer to (.+?)\s*, offering(?: |$)", parts[0])
        if counter and counter[1] != counter[2]:
            proposer, recipient = counter.groups()
            end = counter.end()
        elif author:
            proposer, recipient = author[1], None
            end = author.end()
        else:
            continue
        remainder = parts[0][end:]
        sides = _price_sides(([remainder] if remainder else []) + parts[1:])
        if sides is None:
            continue
        give, receive = map(_feed_basket, sides)
        if give is not None and receive is not None:
            posts.append(TradePost(proposer, recipient, give, receive))
    return tuple(posts)
