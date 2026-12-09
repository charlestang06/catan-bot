"""Stage a directed counteroffer against a particular rendered parent."""

import re
from dataclasses import replace

from ...contracts import RESOURCES, Action
from ...trades import validate_trade_offer
from ..errors import PerceptionError, PerceptionPending
from .logs import LogHistory
from .semantics import _parts, _resources

COUNTER = "COUNTER_TRADE"
TAKE_COUNTER = "ACCEPT_COUNTER_TRADE"
QUICK_TRADE_ACTIONS = frozenset({
    COUNTER, TAKE_COUNTER, "ACCEPT_TRADE", "REJECT_TRADE", "FINALIZE_TRADE", "MARITIME_TRADE",
})


def choose_counter(policy, view):
    """Use ordinary reply evaluation on revised, fundable prices."""
    parent = view.context.offer
    proposer_cards = next(p.resource_count for p in view.players if p.player_id == parent.proposer)
    accept = Action("ACCEPT_TRADE", offer_id=parent.offer_id)
    reject = Action("REJECT_TRADE", offer_id=parent.offer_id)
    for alternative in _counter_prices(parent, view.hand):
        context = replace(view.context, offer=alternative)
        candidate = replace(view, context=context, legal_actions=(reject, accept))
        if (
            max(alternative.give) <= 19
            and sum(alternative.give) <= proposer_cards
            and validate_trade_offer(alternative, candidate, context)
            and policy.act(candidate) == accept
        ):
            return Action(
                COUNTER,
                partner=parent.proposer,
                offer_id=parent.offer_id,
                give=alternative.receive,
                receive=alternative.give,
            )
    return None


def funded_draft(give, hand):
    return tuple(min(wanted, held) for wanted, held in zip(give, hand, strict=True))


def _counter_prices(parent, hand):
    available = funded_draft(parent.receive, hand)
    if available != parent.receive:
        if any(available):
            yield replace(parent, receive=available)
        for index, held in enumerate(hand):
            if held and not parent.give[index] and not parent.receive[index]:
                payment = min(held, sum(parent.receive))
                yield replace(
                    parent,
                    receive=tuple(payment if index == i else 0 for i in range(len(RESOURCES))),
                )
        return
    for side in ("receive", "give"):
        original = getattr(parent, side)
        for index, count in enumerate(original):
            if count:
                cards = list(original)
                cards[index] += -1 if side == "receive" else 1
                yield replace(parent, **{side: tuple(cards)})


def verify_counter_choice(view, action):
    parent = view.context.offer
    return (
        view.context.kind == "TRADE_RESPONSE"
        and parent is not None
        and parent.recipient == view.player_id
        and parent.proposer == view.context.turn_owner
        and action
        == Action(
            COUNTER,
            partner=parent.proposer,
            offer_id=parent.offer_id,
            give=action.give,
            receive=action.receive,
        )
        and (action.give, action.receive) != (parent.receive, parent.give)
        and any(action.give)
        and any(action.receive)
        and all(
            g <= n and not (g and r) and r <= 19
            for n, g, r in zip(view.hand, action.give, action.receive, strict=True)
        )
    )


def counter_edits(parent, action, *, initial_give=None):
    """Clear unwanted selections before adding cards to either side."""
    initial = (*(parent.receive if initial_give is None else initial_give), *parent.give)
    desired = (*action.give, *action.receive)
    return tuple(
        (index, change)
        for change in (-1, 1)
        for index, (old, new) in enumerate(zip(initial, desired, strict=True))
        for _ in range(max(0, (new - old) * change))
    )


def counter_draft(parent, action, clicked, initial_give):
    edits = counter_edits(parent, action, initial_give=initial_give)
    expected = [*initial_give, *parent.give]
    for index, change in edits[:clicked]:
        expected[index] += change
    return tuple(expected)


def counter_stage(composer, confirmation, parent, action, clicked, *, initial_give=None):
    if composer is None:
        raise PerceptionPending("waiting for the prefilled counteroffer")
    initial_give = parent.receive if initial_give is None else initial_give
    edits = counter_edits(parent, action, initial_give=initial_give)
    if (*composer.give, *composer.receive) != counter_draft(parent, action, clicked, initial_give):
        raise PerceptionPending("waiting for the exact counteroffer draft")
    if clicked == len(edits):
        point = confirmation
    else:
        index, change = edits[clicked]
        if change < 0:
            buttons = composer.give_draft if index < 5 else composer.receive_draft
        else:
            buttons = composer.give_buttons if index < 5 else composer.receive_buttons
        options = {point for resource, point in buttons if resource == index % 5}
        point = next(iter(options)) if len(options) == 1 else None
    if point is None:
        raise PerceptionPending("waiting for one actionable counteroffer control")
    return point


def counter_receipts(before, after):
    """Read fresh counter posts with exact named parties and known terms."""
    history = LogHistory()
    history.ingest(before)
    update = history.ingest(after)
    receipts = []
    for row in update.new_rows:
        parts = _parts(row)
        if not parts or not isinstance(parts[0], str):
            continue
        owner = re.fullmatch(r"(.+) proposed counter offer to (.+?)\s*, offering", parts[0])
        if owner is None or owner[1] == owner[2]:
            continue
        if parts.count("for") != 1:
            continue
        separator = parts.index("for")
        give, _ = _resources(parts[1:separator])
        receive, _ = _resources(parts[separator + 1 :])
        if (
            give is not None
            and receive is not None
            and not (give.unknown_count or receive.unknown_count)
        ):
            receipts.append((*owner.groups(), give.known, receive.known))
    return tuple(receipts)


def counter_posted(before, after, action, guest, proposer):
    """Only a fresh, exact, directed feed receipt acknowledges the post."""
    guest = " ".join((guest or "").split())
    proposer = " ".join((proposer or "").split())
    matches = counter_receipts(before, after).count((guest, proposer, action.give, action.receive))
    if matches > 1:
        raise PerceptionError("multiple fresh receipts match the submitted counteroffer")
    return matches == 1
