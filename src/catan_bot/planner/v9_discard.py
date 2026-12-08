"""Select a whole hand to keep, then return its discards one card at a time."""

from itertools import islice

import numpy as np

from ..contracts import RESOURCES
from .v9_discard_search import rerank_finalists, winning_costs
from .v9_neural_value import NeuralEconomy, inventory_values

_BATCH_SIZE = 512
_FINALIST_COUNT = 8


def retained_hands(hand, keep):
    """Yield bounded resource-count vectors of size keep, in lexicographic order."""
    suffix = [0] * (len(hand) + 1)
    for i in reversed(range(len(hand))):
        suffix[i] = suffix[i + 1] + hand[i]

    def visit(i, left, prefix):
        if i == len(hand) - 1:
            yield (*prefix, left)
            return
        minimum = max(0, left - suffix[i + 1])
        for n in range(minimum, min(hand[i], left) + 1):
            yield from visit(i + 1, left - n, (*prefix, n))

    if 0 <= keep <= suffix[0]:
        yield from visit(0, keep, ())


def _top_indices(hands, scores, limit, win_costs):
    order = np.argsort(-scores, kind="stable")
    if not win_costs or len(order) <= limit:
        return order[:limit]
    selected = order[:limit].copy()
    # Reserve one finalist for a directly funded one-build finish on our turn.
    # A low inventory logit must not prune a certain winning city, for example.
    funded = np.logical_or.reduce([(hands >= cost).all(axis=1) for cost in win_costs])
    if funded.any() and not funded[selected].any():
        selected[-1] = order[funded[order]][0]
    return selected


def _retained_target(view, search, discardable):
    hand = np.asarray(view.hand)
    economy = NeuralEconomy(view, view.player_id, hand)
    choices = retained_hands(view.hand, sum(view.hand) - view.context.discard_remaining)
    on_turn = view.player_id == view.context.turn_owner
    win_costs = winning_costs(view) if search and on_turn else ()
    limit = _FINALIST_COUNT if search else 1
    finalists = np.empty((0, len(hand)), dtype=int)
    scores = np.empty(0)
    while batch := tuple(islice(choices, _BATCH_SIZE)):
        hands = np.asarray(batch)
        # An adapter may expose only a subset of held resources on this prompt.
        reachable = (hands[:, discardable] < hand[discardable]).any(axis=1)
        hands = hands[reachable]
        if len(hands):
            values = inventory_values(economy.root, hands)
            scores = np.concatenate((scores, values))
            finalists = np.concatenate((finalists, hands))
            order = _top_indices(finalists, scores, limit, win_costs)
            scores, finalists = scores[order], finalists[order]
    if not len(finalists):
        raise ValueError("discard prompt has no reachable retained hand")
    index = 0
    if search and len(finalists) > 1:
        index = rerank_finalists(view, finalists, scores, economy=economy)
    return tuple(finalists[index])


class DiscardPlanner:
    """Keep the selected target across consecutive discard actions for one player."""

    def __init__(self, *, search):
        self.search = search
        self._target = None
        self._current = self._next = None

    def act(self, view):
        ctx = view.context
        if not 0 < ctx.discard_remaining <= sum(view.hand):
            raise ValueError("discard_remaining must be positive and within the hand")
        by_resource = {a.resource: a for a in view.legal_actions if a.kind == "DISCARD_RESOURCE"}
        legal = [i for i, r in enumerate(RESOURCES) if view.hand[i] and r in by_resource]
        if not legal:
            raise ValueError("discard requires a legal resource in hand")
        if len(legal) == 1:
            return by_resource[RESOURCES[legal[0]]]

        # A different seat, turn, board or unexpected post-action hand starts a new plan.
        episode = (view.board, view.player_id, ctx.turn_owner, ctx.turn_number)
        key = (episode, ctx.version, view.hand, ctx.discard_remaining)
        if key not in (self._current, self._next) or not any(
            view.hand[i] > self._target[i] for i in legal
        ):
            self._target = _retained_target(view, self.search, legal)

        discard = next(i for i in legal if view.hand[i] > self._target[i])
        following = list(view.hand)
        following[discard] -= 1
        self._current = key
        self._next = (episode, ctx.version + 1, tuple(following), ctx.discard_remaining - 1)
        return by_resource[RESOURCES[discard]]
