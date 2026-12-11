"""Development-card eligibility, controls, and drafts for the rendered game."""

from __future__ import annotations

from itertools import combinations_with_replacement

from ...contracts import RESOURCES, Action
from ...settlement_sites import connectable_road_edges
from ..errors import PerceptionError, PerceptionPending

CARD_TITLES = {
    "PLAY_KNIGHT_CARD": "Knight",
    "PLAY_YEAR_OF_PLENTY": "Year of Plenty",
    "PLAY_MONOPOLY": "Monopoly",
    "PLAY_ROAD_BUILDING": "Road Building",
}
CARD_INDEX = {kind: index for index, kind in enumerate(CARD_TITLES)}


class DevelopmentTurn:
    """Remember private purchases and the one play permitted on the current turn."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.fresh = (0, 0, 0, 0, 0)
        self.last_use = None
        self.last_change = None
        self.rolled_before_play = None

    def advance(self, view):
        if self.last_change is None:
            return
        # The live turn indicator can establish a pass even when the feed
        # has dropped the opponent's roll.
        if view.context.turn_owner != view.player_id or any(
            event.kind == "DICE_ROLL"
            and event.actor not in (None, view.player_id)
            and event.sequence > self.last_change
            for event in view.events
        ):
            self.reset()

    def bought(self, before, after):
        self.fresh = tuple(
            recent + new - old
            for recent, old, new in zip(
                self.fresh, before.development, after.development, strict=True
            )
        )
        self.last_change = after.context.version

    def played(self, kind, before, after):
        self.last_use = kind
        self.last_change = after.context.version
        self.rolled_before_play = before.context.has_rolled

    def resume(self, view, events):
        """Recover eligibility when the visible feed covers this whole turn."""
        self.last_change = view.context.version
        self.fresh = view.development
        if self.last_use is not None or not view.context.has_rolled:
            return
        rolls = [i for i, event in enumerate(events) if event.kind == "DICE_ROLL"]
        if len(rolls) < 2:
            return
        previous, current = rolls[-2:]
        if events[previous].actor in (None, view.player_id) or events[current].actor != view.player_id:
            return
        own_events = [event for event in events[previous + 1:] if event.actor == view.player_id]
        played = next((event.kind for event in own_events if event.kind in CARD_INDEX), None)
        if played is not None:
            self.last_use = played
            self.rolled_before_play = True
            return
        purchases = sum(event.count for event in own_events if event.kind == "BUY_DEVELOPMENT_CARD")
        # A purchase without a named card can make any one held card fresh.
        self.fresh = tuple(min(held, purchases) for held in view.development)

    def menu(self, view, ledger):
        if (
            view.context.actor != view.player_id
            or view.context.kind != "PLAY_TURN"
            or ledger.prompt not in ("Roll Dice", "Your Turn")
            or view.context.free_roads
            or self.last_use is not None
            or ledger.card_dialog is not None
            or ledger.discard is not None
            or ledger.composer is not None
        ):
            return ()
        options = []
        available = dict(ledger.card_tools)
        for kind, index in CARD_INDEX.items():
            if view.development[index] <= self.fresh[index] or index not in available:
                continue
            point = available[index]
            if kind == "PLAY_MONOPOLY":
                options.extend((Action(kind, resource=resource), point) for resource in RESOURCES)
            elif kind == "PLAY_YEAR_OF_PLENTY":
                stocked = [i for i, count in enumerate(view.bank) if count]
                if sum(view.bank) == 1:
                    options.append((Action(kind, resource=RESOURCES[stocked[0]]), point))
                elif sum(view.bank) >= 2:
                    options.extend(
                        (
                            Action(
                                kind, resource=RESOURCES[first], second_resource=RESOURCES[second]
                            ),
                            point,
                        )
                        for first, second in combinations_with_replacement(stocked, 2)
                        if first != second or view.bank[first] >= 2
                    )
            elif kind == "PLAY_ROAD_BUILDING":
                own = view.players[view.player_id]
                if own.roads_left and connectable_road_edges(
                    view.board, view.buildings, view.roads, view.player_id
                ):
                    options.append((Action(kind), point))
            else:
                options.append((Action(kind), point))
        return tuple(options)


def card_stage(action, dialog, index):
    if dialog is None:
        raise PerceptionPending("waiting for the selected development-card dialog")
    if dialog.title != CARD_TITLES[action.kind]:
        raise PerceptionError("the visible development-card dialog does not match the chosen card")
    picks = tuple(
        RESOURCES.index(resource)
        for resource in (action.resource, action.second_resource)
        if resource is not None
    )
    expected = tuple(picks[: index - 1].count(i) for i in range(5))
    if dialog.picks != expected:
        raise PerceptionPending("waiting for the exact selected development-card resources")
    if index == len(picks) + 1:
        point = dialog.confirm
    elif index <= len(picks):
        points = {point for resource, point in dialog.choices if resource == picks[index - 1]}
        point = next(iter(points)) if len(points) == 1 else None
    else:
        raise PerceptionPending("waiting for the committed development-card receipt")
    if point is None:
        raise PerceptionPending("waiting for the exact development-card control to be actionable")
    return point
