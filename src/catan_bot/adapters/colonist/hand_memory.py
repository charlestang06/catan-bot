"""Carry public evidence about rival resource cards between Colonist decisions."""

from collections import Counter

from ...consequences import PUBLIC_BUILD_COSTS
from ...contracts import RESOURCES, ZERO


class OpponentHandMemory:
    """Track conservative resource floors while the visible feed stays continuous."""

    def __init__(self):
        self.floors = {}
        self.totals = {}
        self.seen_rows = set()

    def observe(self, view, events, offers, ids, *, continuous):
        totals = {
            player.player_id: player.resource_count
            for player in view.players if player.player_id != view.player_id
        }
        posted = set()
        if continuous and self.totals:
            net = Counter()
            for event in events:
                if event.kind == "HAND_OFFER":
                    posted.add((event.actor, event.give, event.receive))
                    if event.actor in totals:
                        self._require(event.actor, event.give)
                else:
                    self._apply(event, totals, net)
            for seat, total in totals.items():
                # An unexplained loss can have taken cards of any resource.
                loss = max(0, self.totals.get(seat, total) + net[seat] - total)
                if loss:
                    self._change(seat, unknown_loss=loss)
        else:
            self.floors.clear()

        rows = {
            (offer.row_id, ids[offer.proposer], offer.give, offer.receive)
            for offer in offers if offer.row_id and offer.exact and ids[offer.proposer] in totals
        }
        # Rendered rows can stay open or briefly disappear after a reply.
        for _, seat, give, receive in rows - self.seen_rows:
            if (seat, give, receive) not in posted and sum(give) <= totals[seat]:
                self._require(seat, give)
        self.seen_rows.update(rows)
        self.totals = totals
        self.floors = {
            seat: floor for seat, floor in self.floors.items() if 0 < sum(floor) <= totals[seat]
        }

    def _require(self, seat, give):
        self.floors[seat] = tuple(map(max, self.floors.get(seat, ZERO), give))

    def _change(self, seat, give=ZERO, receive=ZERO, unknown_loss=0):
        self.floors[seat] = tuple(
            max(0, held - spent - unknown_loss) + gained
            for held, spent, gained in zip(self.floors.get(seat, ZERO), give, receive, strict=True)
        )

    def _apply(self, event, totals, net):
        give, receive = event.give, event.receive
        unknown_loss = 0
        if event.kind == "STEAL" and event.resource in RESOURCES:
            receive = tuple(event.count if resource == event.resource else 0 for resource in RESOURCES)
        elif event.kind == "MONOPOLY_TRANSFER" and event.resource in RESOURCES:
            index = RESOURCES.index(event.resource)
            for seat in totals.keys() - {event.actor}:
                floor = self.floors.get(seat, ZERO)
                self.floors[seat] = (*floor[:index], 0, *floor[index + 1:])
            receive = tuple(event.count if i == index else 0 for i in range(len(RESOURCES)))
        elif event.kind == "BUY_DEVELOPMENT_CARD":
            give = PUBLIC_BUILD_COSTS[event.kind]
        elif event.kind == "HAND_HIDDEN_DISCARD":
            unknown_loss = event.count
        elif event.kind not in ("RESOURCE_GAIN", "MARITIME_TRADE", "DOMESTIC_TRADE", "DISCARD_BATCH"):
            return

        if event.actor in totals:
            self._change(event.actor, give, receive, unknown_loss)
            net[event.actor] += sum(receive) - sum(give) - unknown_loss
        if event.recipient in totals and event.kind in ("DOMESTIC_TRADE", "STEAL"):
            self._change(event.recipient, receive, give)
            net[event.recipient] += sum(give) - sum(receive)
