"""Stage a directed counteroffer against a particular rendered parent."""

from dataclasses import replace
from itertools import product

from ...contracts import RESOURCES, Action
from ...trades import validate_trade_offer
from ..errors import PerceptionError, PerceptionPending
from .trade_terms import TradeBasket, trade_posts

COUNTER = "COUNTER_TRADE"
TAKE_COUNTER = "ACCEPT_COUNTER_TRADE"
QUICK_TRADE_ACTIONS = frozenset({
    COUNTER, TAKE_COUNTER, "ACCEPT_TRADE", "REJECT_TRADE", "FINALIZE_TRADE", "MARITIME_TRADE",
})
WILDCARD_DRAFT_CARD = len(RESOURCES)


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


def choose_wildcard_counter(policy, view, row, ids):
    """Evaluate funded concrete versions of the displayed open price."""
    def prices(known, count):
        if not count:
            return (known,)
        return tuple(
            tuple(n + (count if i == resource else 0) for i, n in enumerate(known))
            for resource in range(len(RESOURCES))
        )

    reject = Action("REJECT_TRADE", offer_id=row.row_id)
    accept = Action("ACCEPT_TRADE", offer_id=row.row_id)
    proposer = ids[row.proposer]
    proposer_cards = next(p.resource_count for p in view.players if p.player_id == proposer)
    rival_supply = (
        None if view.bank is None else tuple(
            total - stock - held
            for total, stock, held in zip(view.rules.bank_resources, view.bank, view.hand, strict=True)
        )
    )
    for give, receive in product(prices(row.give, row.give_any), prices(row.receive, row.receive_any)):
        if sum(give) > proposer_cards:
            continue
        if rival_supply is not None and any(n > stock for n, stock in zip(give, rival_supply, strict=True)):
            continue
        offer = row.concrete_offer(ids, visible_price=(give, receive))
        if offer is None:
            continue
        context = replace(view.context, offer=offer)
        candidate = replace(view, context=context, legal_actions=(reject, accept))
        if validate_trade_offer(offer, candidate, context) and policy.act(candidate) == accept:
            return Action(COUNTER, partner=proposer, offer_id=row.row_id, give=receive, receive=give)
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


def verify_counter_choice(view, action, *, row=None):
    parent = view.context.offer
    if parent is None:
        return (
            row is not None
            and view.context.kind == "TRADE_RESPONSE"
            and row.recipient == view.context.actor == view.player_id
            and row.proposer != row.recipient
            and row.proposer == view.context.turn_owner
            and bool(row.give_any or row.receive_any)
            and action == Action(
                COUNTER, partner=row.proposer, offer_id=row.offer_id,
                give=action.give, receive=action.receive,
            )
            and TradeBasket(row.give, row.give_any).matches(action.receive)
            and TradeBasket(row.receive, row.receive_any).matches(action.give)
            and _funded_counter(view, action)
        )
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
        and _funded_counter(view, action)
    )


def _funded_counter(view, action):
    return any(action.give) and any(action.receive) and all(
        g <= n and not (g and r) and r <= 19
        for n, g, r in zip(view.hand, action.give, action.receive, strict=True)
    )


def counter_contents(composer):
    return (*composer.give, *composer.receive, composer.give_any, composer.receive_any)


def counter_edits(initial, action):
    """Clear unwanted selections before adding cards to either side."""
    desired = (*action.give, *action.receive, 0, 0)
    return tuple(
        (index, change)
        for change in (-1, 1)
        for index, (old, new) in enumerate(zip(initial, desired, strict=True))
        for _ in range(max(0, (new - old) * change))
    )


def counter_draft(initial, action, clicked):
    edits = counter_edits(initial, action)
    expected = list(initial)
    for index, change in edits[:clicked]:
        expected[index] += change
    return tuple(expected)


def counter_stage(composer, confirmation, initial, action, clicked):
    if composer is None:
        raise PerceptionPending("waiting for the prefilled counteroffer")
    edits = counter_edits(initial, action)
    if counter_contents(composer) != counter_draft(initial, action, clicked):
        raise PerceptionPending("waiting for the exact counteroffer draft")
    if clicked == len(edits):
        point = confirmation
    else:
        index, change = edits[clicked]
        if index >= 2 * len(RESOURCES):
            buttons = composer.give_draft if index == 2 * len(RESOURCES) else composer.receive_draft
            target = WILDCARD_DRAFT_CARD
        elif change < 0:
            buttons = composer.give_draft if index < 5 else composer.receive_draft
            target = index % len(RESOURCES)
        else:
            buttons = composer.give_buttons if index < 5 else composer.receive_buttons
            target = index % len(RESOURCES)
        options = {point for resource, point in buttons if resource == target}
        point = next(iter(options)) if len(options) == 1 else None
    if point is None:
        raise PerceptionPending("waiting for one actionable counteroffer control")
    return point


def directed_counter_rows(rows, owner, parent_id):
    """Project a revised owner price into the willing seller's perspective.

    Colonist can show the counter as another withdrawable price beneath
    the owner's invitation. Each enabled seller check is a candidate only.
    The market still requires a fresh receipt naming that exact seller.
    """
    for row in rows:
        if row.proposer != owner:
            yield row
        elif (
            row.row_id not in (None, parent_id) and row.exact
            and row.recipient is None and row.withdraw is not None
        ):
            for seller, point in row.willing:
                if seller != owner and not any(
                    color == seller and status == "rejected" for color, status in row.responses
                ):
                    yield replace(
                        row, proposer=seller, recipient=owner, give=row.receive, receive=row.give,
                        willing=(), withdraw=None, responses=(), replies=(("icon_check", point),),
                    )


def counter_receipts(before, after):
    """Read fresh counter posts with exact named parties and known terms."""
    return tuple(
        (post.proposer, post.recipient, post.give.known, post.receive.known)
        for post in trade_posts(before, after)
        if post.recipient is not None and post.exact
    )


def counter_posted(before, after, action, guest, proposer):
    """Only a fresh, exact, directed feed receipt acknowledges the post."""
    guest = " ".join((guest or "").split())
    proposer = " ".join((proposer or "").split())
    matches = counter_receipts(before, after).count((guest, proposer, action.give, action.receive))
    if matches > 1:
        raise PerceptionError("multiple fresh receipts match the submitted counteroffer")
    return matches == 1
