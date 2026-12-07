"""Action-specific commitment checks for normalized, player-visible browser evidence."""

from ...contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Observation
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


def verifies_commit(before: Observation, action: Action, after: Observation) -> bool:
    kind, actor = action.kind, before.player_id
    if after.context.version <= before.context.version:
        return False
    events = tuple(event for event in after.events if event.sequence > before.context.version)
    own_events = tuple(event for event in events if event.actor == actor)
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
        return (
            added.count(1) == 1
            and added.count(0) == len(DEVELOPMENT_CARDS) - 1
            and after.hand == tuple(n - c for n, c in zip(before.hand, (0, 0, 1, 1, 1)))
            and any(e.kind == kind for e in own_events)
        )
    if kind in _PLAYED_CARD:
        card = DEVELOPMENT_CARDS.index(_PLAYED_CARD[kind])
        if after.development != tuple(
            n - (i == card) for i, n in enumerate(before.development)
        ) or not any(e.kind == kind for e in own_events):
            return False
        if kind == "PLAY_YEAR_OF_PLENTY":
            return after.hand == tuple(
                n + (r == action.resource) + (r == action.second_resource)
                for r, n in zip(RESOURCES, before.hand)
            )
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
    if kind == "FINALIZE_TRADE":
        # A proposer-perspective receipt records the counterparty as recipient.
        return _hand_after(before, after, action.give, action.receive) and any(
            e.kind == "DOMESTIC_TRADE"
            and e.recipient == action.partner
            and e.give == action.give
            and e.receive == action.receive
            for e in own_events
        )
    if kind == "ROLL":
        return _expected_transition(before, action, after) and any(
            e.kind == "DICE_ROLL" and 2 <= e.count <= 12 for e in own_events
        )
    return _expected_transition(before, action, after)
