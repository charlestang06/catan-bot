"""Action-specific commitment checks for normalized, player-visible browser evidence."""

from ...contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Observation
from .canvas_counter import COUNTER, TAKE_COUNTER, verify_counter_choice
from .decision import year_of_plenty_draw
from .execution import _expected_transition

_PLAYED_CARD = {
    "PLAY_KNIGHT_CARD": "KNIGHT",
    "PLAY_MONOPOLY": "MONOPOLY",
    "PLAY_ROAD_BUILDING": "ROAD_BUILDING",
    "PLAY_YEAR_OF_PLENTY": "YEAR_OF_PLENTY",
}
COMMIT_ACTIONS = frozenset(
    {
        "BUILD_SETTLEMENT",
        "BUILD_CITY",
        "BUILD_ROAD",
        "MOVE_ROBBER",
        "ROLL",
        "END_TURN",
        "DISCARD_RESOURCE",
        "DISCARD_BATCH",
        "BUY_DEVELOPMENT_CARD",
        "MARITIME_TRADE",
        "ACCEPT_TRADE",
        "REJECT_TRADE",
        "FINALIZE_TRADE",
        *_PLAYED_CARD,
    }
)


def _hand_after(before, after, give, receive):
    return after.hand == tuple(
        held - debit + credit
        for held, debit, credit in zip(before.hand, give, receive, strict=True)
    )


def _accepted_trade_hand(before, offer, later_events):
    hand = [held - debit + credit for held, debit, credit in
            zip(before.hand, offer.receive, offer.give, strict=True)]
    for event in later_events:
        if event.kind == "RESOURCE_GAIN" and event.actor == before.player_id:
            hand = [held + gain for held, gain in zip(hand, event.receive, strict=True)]
        elif (
            event.kind == "STEAL" and event.recipient == before.player_id
            and event.actor not in (None, before.player_id) and event.count == 1
            and event.resource in RESOURCES
        ):
            resource = RESOURCES.index(event.resource)
            if not hand[resource]:
                return None
            hand[resource] -= 1
        elif (event.kind == "MONOPOLY_TRANSFER" and event.actor not in (None, before.player_id)
              and event.resource in RESOURCES):
            resource = RESOURCES.index(event.resource)
            if event.count < hand[resource]:
                return None
            hand[resource] = 0
    return tuple(hand)


def verifies_commit(before: Observation, action: Action, after: Observation, *, counter_row=None) -> bool:
    kind, actor = action.kind, before.player_id
    if after.context.version <= before.context.version:
        return False
    events = tuple(event for event in after.events if event.sequence > before.context.version)
    own_events = tuple(event for event in events if event.actor == actor)
    if kind == "DISCARD_BATCH":
        if not (
            before.context.kind == "DISCARD"
            and action == Action("DISCARD_BATCH", give=action.give)
            and sum(action.give) == before.context.discard_remaining
        ):
            return False
        for index, receipt in enumerate(events):
            if receipt.kind != kind or receipt.actor != actor or receipt.give != action.give:
                continue
            # A bot can finish its robber decision before the next stable capture.
            stolen = [
                event.resource for event in events[index + 1 :]
                if event.kind == "STEAL" and event.recipient == actor and event.count == 1
            ]
            debits = tuple(
                given + stolen.count(resource)
                for resource, given in zip(RESOURCES, action.give, strict=True)
            )
            return _hand_after(before, after, debits, action.receive)
        return False
    if kind == "MOVE_ROBBER":
        if not _expected_transition(before, action, after):
            return False
        if action.partner is None:
            return after.hand == before.hand and not any(e.kind == "STEAL" for e in own_events)
        return sum(after.hand) == sum(before.hand) + 1 and any(
            e.kind == "STEAL"
            and e.recipient == action.partner
            and e.count == 1
            and e.resource in RESOURCES
            and after.hand == tuple(n + (r == e.resource) for r, n in zip(RESOURCES, before.hand))
            for e in own_events
        )
    if kind == "BUY_DEVELOPMENT_CARD":
        added = tuple(new - old for old, new in zip(before.development, after.development))
        cost = (0, 0, 1, 1, 1)
        paid_stock = (
            before.bank is not None
            and before.development_cards_remaining is not None
            and after.development_cards_remaining == before.development_cards_remaining - 1
            and after.bank == tuple(n + c for n, c in zip(before.bank, cost))
        )
        return (
            added.count(1) == 1
            and added.count(0) == len(DEVELOPMENT_CARDS) - 1
            and after.hand == tuple(n - c for n, c in zip(before.hand, cost))
            and (paid_stock or any(e.kind == kind for e in own_events))
        )
    if kind in _PLAYED_CARD:
        card = DEVELOPMENT_CARDS.index(_PLAYED_CARD[kind])
        played_knight = (
            kind == "PLAY_KNIGHT_CARD"
            and after.context.kind in ("MOVE_ROBBER", "GAME_END")
            and after.context.actor == actor
            and next(p.played_knights for p in after.players if p.player_id == actor)
            == next(p.played_knights for p in before.players if p.player_id == actor) + 1
        )
        if after.development != tuple(n - (i == card) for i, n in enumerate(before.development)):
            return False
        if kind in ("PLAY_ROAD_BUILDING", "PLAY_YEAR_OF_PLENTY") and (
            after.context.turn_owner != before.context.turn_owner
            or after.context.turn_number != before.context.turn_number
            or after.context.has_rolled != before.context.has_rolled
        ):
            return False
        if kind == "PLAY_ROAD_BUILDING":
            return (
                after.context.actor == actor
                and not before.context.free_roads
                and after.bank == before.bank
                and after.hand == before.hand
                and after.buildings == before.buildings
                and after.roads == before.roads
                and after.robber_tile == before.robber_tile
                and after.context.free_roads in (1, 2)
                and bool(after.legal_actions)
                and all(edge.kind == "BUILD_ROAD" for edge in after.legal_actions)
            )
        if kind == "PLAY_YEAR_OF_PLENTY":
            draw = year_of_plenty_draw(action)
            if action.resource not in RESOURCES or action.second_resource not in (None, *RESOURCES):
                return False
            if before.bank is not None:
                remaining = tuple(stock - picked for stock, picked in zip(before.bank, draw))
                if min(remaining) < 0 or (after.bank is not None and after.bank != remaining):
                    return False
            return (
                after.hand == tuple(n + picked for n, picked in zip(before.hand, draw, strict=True))
                and after.buildings == before.buildings
                and after.roads == before.roads
                and after.robber_tile == before.robber_tile
                and all(
                    new.resource_count == old.resource_count
                    for old, new in zip(before.players, after.players, strict=True)
                    if old.player_id != actor
                )
            )
        if not (played_knight or any(e.kind == kind for e in own_events)):
            return False
        if kind == "PLAY_MONOPOLY":
            # A visible declaration must identify the resource even when the transfer is zero.
            return any(
                e.kind == kind and e.resource == action.resource for e in own_events
            ) and all(
                (new >= old if r == action.resource else new == old)
                for r, old, new in zip(RESOURCES, before.hand, after.hand)
            )
        return after.hand == before.hand
    if kind == "MARITIME_TRADE":
        return _hand_after(before, after, action.give, action.receive) and any(
            e.kind == kind and e.give == action.give and e.receive == action.receive
            for e in own_events
        )
    if kind == "ACCEPT_TRADE":
        offer = before.context.offer
        if offer is None or after.context.offer == offer:
            return False
        for index, receipt in enumerate(events):
            if (
                receipt.kind != "DOMESTIC_TRADE"
                or (receipt.actor, receipt.recipient) != (offer.proposer, actor)
                or (receipt.give, receipt.receive) != (offer.give, offer.receive)
            ):
                continue
            return after.hand == _accepted_trade_hand(before, offer, events[index + 1 :])
        return _expected_transition(before, action, after)
    if kind == "FINALIZE_TRADE":
        # A proposer-perspective receipt records the counterparty as recipient.
        return _hand_after(before, after, action.give, action.receive) and any(
            e.kind == "DOMESTIC_TRADE"
            and e.recipient == action.partner
            and e.give == action.give
            and e.receive == action.receive
            for e in own_events
        )
    if kind in (COUNTER, TAKE_COUNTER):
        return (
            (verify_counter_choice(before, action, row=counter_row) if kind == COUNTER else (
                before.context.actor == before.context.turn_owner == before.player_id
                and action in before.legal_actions
            ))
            and _hand_after(before, after, action.give, action.receive)
            and before.bank == after.bank
            and before.buildings == after.buildings
            and before.roads == after.roads
            and before.robber_tile == after.robber_tile
            and any(
                e.kind == "DOMESTIC_TRADE" and (
                    (e.actor, e.recipient, e.give, e.receive)
                    == (actor, action.partner, action.give, action.receive)
                    or (e.actor, e.recipient, e.give, e.receive)
                    == (action.partner, actor, action.receive, action.give)
                )
                for e in events
            )
        )
    if kind == "ROLL":
        if not _expected_transition(before, action, after):
            return False
        if any(
            e.kind == "DICE_ROLL" and 2 <= e.count <= 12 for e in own_events
        ):
            return True
        # The screen can advance past the roll without retaining the feed row.
        return (
            before.context.turn_owner == after.context.turn_owner == actor
            and before.context.turn_number == after.context.turn_number
            and not any(e.kind == "DICE_ROLL" for e in events)
            and before.buildings == after.buildings
            and before.roads == after.roads
            and before.robber_tile == after.robber_tile
        )
    return _expected_transition(before, action, after)
