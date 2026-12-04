from dataclasses import replace
from itertools import product

import numpy as np
import pytest

from colonist_rl.contracts import RESOURCES, Action, Building
from colonist_rl.planner import v9_discard
from colonist_rl.planner.v9_discard import (
    DiscardPlanner,
    retained_hands,
)
from colonist_rl.planner.v9_neural_value import NeuralEconomy, inventory_values
from colonist_rl.simulator import FourPlayerGame


def discard_view(hand, remaining):
    v = FourPlayerGame().reset(19)
    return replace(
        v,
        hand=hand,
        buildings=(Building(3, v.player_id), Building(12, v.player_id, 2)),
        context=replace(
            v.context,
            kind="DISCARD",
            turn_owner=(v.player_id + 1) % 4,
            turn_number=32,
            discard_remaining=remaining,
        ),
        legal_actions=tuple(
            Action("DISCARD_RESOURCE", resource=r) for r, n in zip(RESOURCES, hand) if n
        ),
    )


def after_discard(v, action):
    assert any(a is action for a in v.legal_actions)
    i = RESOURCES.index(action.resource)
    hand = tuple(n - (j == i) for j, n in enumerate(v.hand))
    return replace(
        v,
        hand=hand,
        context=replace(
            v.context,
            version=v.context.version + 1,
            discard_remaining=v.context.discard_remaining - 1,
        ),
        legal_actions=tuple(a for a in v.legal_actions if hand[RESOURCES.index(a.resource)]),
    )


def all_keeps(hand, remaining):
    return [c for c in product(*(range(n + 1) for n in hand)) if sum(c) == sum(hand) - remaining]


@pytest.mark.parametrize(
    "hand,remaining",
    [((0, 0, 0, 0, 9), 4), ((3, 2, 4, 0, 2), 5), ((3, 2, 0, 2, 1), 1), ((0, 0, 0, 0, 0), 0)],
)
def test_bounded_enumeration_matches_complete_legal_set(hand, remaining):
    assert list(retained_hands(hand, sum(hand) - remaining)) == all_keeps(hand, remaining)


@pytest.mark.parametrize("stock", [0, 5, None])
def test_static_discard_keeps_highest_production_v9_value_even_midway(stock, monkeypatch):
    # Three remaining out of nine cards can occur midway through a larger discard.
    view = replace(discard_view((1, 1, 1, 3, 3), 3), development_cards_remaining=stock)
    inventory = NeuralEconomy(view, view.player_id, view.hand).root
    keeps = all_keeps(view.hand, view.context.discard_remaining)
    values = np.array([inventory.value(h) for h in keeps])
    assert np.allclose(inventory_values(inventory, np.asarray(keeps)), values)
    # Exercise the merge between chunks, with the global optimum in a later chunk.
    monkeypatch.setattr(v9_discard, "_BATCH_SIZE", 3)
    planner = DiscardPlanner(search=False)
    while view.context.discard_remaining:
        view = after_discard(view, planner.act(view))
    assert inventory.value(view.hand) == pytest.approx(max(values))


def test_restricted_discard_selects_an_offered_resource():
    view = discard_view((1, 1, 2, 2, 3), 4)
    view = replace(
        view, legal_actions=tuple(a for a in view.legal_actions if a.resource in ("ORE", "WHEAT"))
    )
    assert DiscardPlanner(search=False).act(view) in view.legal_actions


def test_search_target_is_reused_only_for_expected_actions(monkeypatch):
    calls = []

    def select_last(view, finalists, scores, *, economy):
        calls.append(tuple(finalists[-1]))
        assert np.all(np.diff(scores) <= 0)
        assert len(finalists) <= v9_discard._FINALIST_COUNT
        return len(finalists) - 1

    monkeypatch.setattr(v9_discard, "rerank_finalists", select_last)
    initial = discard_view((2, 1, 1, 2, 3), 4)
    view = initial
    planner = DiscardPlanner(search=True)
    while view.context.discard_remaining:
        action = planner.act(view)
        assert planner.act(view) is action
        view = after_discard(view, action)
    assert calls == [view.hand]

    # Even if the version and remaining count match, an unexpected hand requires a fresh plan.
    action = planner.act(initial)
    after_other_choice = after_discard(
        initial, next(a for a in initial.legal_actions if a != action)
    )
    planner.act(after_other_choice)
    assert len(calls) == 3


def test_search_keeps_winning_city_even_if_inventory_ranks_it_last(monkeypatch):
    initial = discard_view((2, 2, 1, 2, 3), 5)
    view = replace(
        initial,
        context=replace(initial.context, turn_owner=initial.player_id),
        players=tuple(
            replace(p, victory_points=8) if p.player_id == initial.player_id else p
            for p in initial.players
        ),
        development=(0, 0, 0, 0, 1),
    )
    city = (0, 0, 0, 2, 3)

    def prefer_other_hands(inventory, hands):
        return -(hands == city).all(axis=1).astype(float)

    monkeypatch.setattr(v9_discard, "inventory_values", prefer_other_hands)
    monkeypatch.setattr(v9_discard, "_BATCH_SIZE", 3)
    assert len(all_keeps(view.hand, view.context.discard_remaining)) > v9_discard._FINALIST_COUNT
    planner = DiscardPlanner(search=True)
    while view.context.discard_remaining:
        view = after_discard(view, planner.act(view))
    assert view.hand == city
