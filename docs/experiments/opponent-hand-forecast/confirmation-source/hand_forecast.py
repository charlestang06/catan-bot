"""Observer-only forecasting experiments; never used to select playing actions."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from math import exp

from .beliefs import BeliefLedger


def supplies(hand, basket):
    return all(h >= n for h, n in zip(hand, basket))


@lru_cache(32768)
def utility(hand, goals):
    return max(weight * sum(min(h, n) for h, n in zip(hand, cost)) / sum(cost)
               for cost, weight in goals) + .025 * sum(min(n, 4) for n in hand)


class ForecastLedger(BeliefLedger):
    """Joint posterior with persistent disclosures and optional behavioral likelihoods.

    Hard evidence changes conservative bounds. Behavioral evidence changes weights
    only. Unknown replies do nothing. A random-discard mixture keeps every legal
    discard possible even under a misspecified strategic policy.
    """
    def __init__(self, *, disclosure=False, strategic=False, behavior=False, **kwargs):
        super().__init__(**kwargs)
        self.disclosure = disclosure
        self.strategic = strategic
        self.behavior = behavior
        self.willingness = {p: [2., 2.] for p in self.player_ids}

    def require(self, player, basket):
        p = self._index(player)
        bounds = list(self._bounds)
        lo, hi = bounds[p]
        bounds[p] = (tuple(map(max, lo, basket)), hi)
        self._commit(self._states, self._weights, tuple(bounds), self._totals,
                     self._global, self._exhaustive)

    def reweight(self, likelihood):
        weights = tuple(w * likelihood(s) for s, w in zip(self._states, self._weights))
        total = sum(weights)
        if total > 0:
            self._weights = tuple(w / total for w in weights)

    def offer(self, player, give, receive, goals):
        if self.disclosure:
            self.require(player, give)
        if self.behavior:
            p = self._index(player)
            # Requesting cards is weak evidence of a shortfall, never a hard claim.
            self.reweight(lambda s: .7 + .3 * (not supplies(s[p], receive)))

    def reply(self, player, give, receive, response, goals):
        """give/receive use the proposer's perspective; None means unanswered."""
        if not self.behavior or response is None:
            return
        p = self._index(player)
        yes, no = self.willingness[player]
        willingness = yes / (yes + no)
        def acceptance(s):
            hand = s[p]
            if not supplies(hand, receive):
                return 0.
            after = tuple(h - r + g for h, r, g in zip(hand, receive, give))
            gain = utility(after, goals) - utility(hand, goals)
            return willingness * (0.1 + .9 / (1 + exp(max(-40, min(40, -12 * gain)))))
        predicted_funding = sum(w for s, w in zip(self._states, self._weights)
                                if supplies(s[p], receive))
        predicted_accept = sum(w * acceptance(s) for s, w in zip(self._states, self._weights))
        self.reweight(lambda s: max(1e-4, acceptance(s) if response else 1 - acceptance(s)))
        # Fractional failures avoid teaching that every unfunded refusal is unwillingness.
        if response:
            self.willingness[player][0] += 1
        else:
            self.willingness[player][1] += max(0., predicted_funding - predicted_accept) / max(1e-6, 1 - predicted_accept)

    def hidden_discard(self, player, count, goals):
        if not self.strategic:
            return self.discard(player, count)
        p = self._index(player)
        # Obtain the base ledger's conservative post-discard constraints separately.
        old_states, old_weights, old_exhaustive = self._states, self._weights, self._exhaustive
        self.discard(player, count)
        bounds, totals, global_hand = self._bounds, self._totals, self._global
        states, weights, exhaustive = old_states, old_weights, old_exhaustive
        for _ in range(count):
            weighted = defaultdict(float)
            for state, weight in zip(states, weights):
                hand = state[p]
                choices = []
                for r, n in enumerate(hand):
                    if n:
                        after = tuple(v - (j == r) for j, v in enumerate(hand))
                        choices.append((r, after, utility(after, goals) + .01 * n))
                best = max(x[2] for x in choices)
                soft = [exp(80 * (x[2] - best)) for x in choices]
                for (r, after, _), score in zip(choices, soft):
                    updated = list(state)
                    updated[p] = after
                    probability = .2 * hand[r] / sum(hand) + .8 * score / sum(soft)
                    weighted[tuple(updated)] += weight * probability
            states, weights, exhaustive = self._reduce(weighted, exhaustive)
        self._commit(states, weights, bounds, totals, global_hand, exhaustive)

    def predict(self, players, basket):
        indices = [self._index(p) for p in players]
        return sum(w for s, w in zip(self._states, self._weights)
                   if any(supplies(s[p], basket) for p in indices))

    def moments(self, player):
        p = self._index(player)
        return tuple(sum(w * s[p][r] for s, w in zip(self._states, self._weights))
                     for r in range(5))
