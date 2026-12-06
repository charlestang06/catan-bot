"""Live hand forecasts from public market evidence and seat-redacted card events."""

from time import perf_counter

from .contracts import RESOURCES, HandPosterior
from .hand_forecast import ForecastLedger
from .opponents import public_recipe_goals


class LiveHandForecast:
    """A separate forecast ledger for each policy using the improved trade estimates."""

    def __init__(self, seed, seats):
        self.ledgers = {
            p: ForecastLedger(player_count=4, seed=seed + p, disclosure=True,
                              strategic=True, behavior=True)
            for p in seats
        }
        self.card_updates = 0
        self.posts = 0
        self.replies = 0
        self.snapshots = 0
        self.elapsed = 0.0

    def record_events(self, player, events, players, buildings):
        """Only receive the event stream that the named observer can see."""
        start = perf_counter()
        ledger = self.ledgers[player]
        for event in events:
            if event.kind == "STEAL":
                ledger.random_draw(event.recipient, event.actor, event.resource)
            elif event.kind == "DISCARD":
                if event.resource is None:
                    goals = public_recipe_goals(players, buildings, event.actor)
                    ledger.hidden_discard(event.actor, event.count, goals)
                else:
                    known = tuple(event.count * (r == event.resource) for r in RESOURCES)
                    ledger.discard(event.actor, event.count, known)
            elif event.kind != "COUNTER_POSTED" and (any(event.give) or any(event.receive)):
                delta = tuple(r - g for r, g in zip(event.receive, event.give))
                ledger.apply_delta(event.recipient, delta)
            else:
                continue
            self.card_updates += 1
        self.elapsed += perf_counter() - start

    def record_post(self, proposer, give, receive, visible_to=None):
        start = perf_counter()
        for observer, ledger in self.ledgers.items():
            if visible_to is None or observer in visible_to:
                ledger.offer(proposer, give, receive, ())
        self.posts += 1
        self.elapsed += perf_counter() - start

    def record_reply(self, player, give, receive, willing, players, buildings, visible_to=None):
        start = perf_counter()
        goals = public_recipe_goals(players, buildings, player)
        for observer, ledger in self.ledgers.items():
            if visible_to is None or observer in visible_to:
                ledger.reply(player, give, receive, willing, goals)
        self.replies += 1
        self.elapsed += perf_counter() - start

    def snapshot(self, player, public_totals, own_hand):
        start = perf_counter()
        ledger = self.ledgers[player]
        ledger.reconcile(public_totals, player, own_hand)
        result = HandPosterior(ledger.player_ids, ledger._states, ledger.weights)
        self.snapshots += 1
        self.elapsed += perf_counter() - start
        return result

    def metrics(self):
        return {
            "observers": sorted(self.ledgers),
            "observer_card_updates": self.card_updates,
            "public_posts": self.posts,
            "explicit_replies": self.replies,
            "snapshots": self.snapshots,
            "update_ms_total": 1000 * self.elapsed,
        }
