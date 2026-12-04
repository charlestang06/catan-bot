from dataclasses import replace

from colonist_rl.adapters.jsettlers import _belief
from colonist_rl.adapters.jsettlers_forecast import NativeHandForecast
from colonist_rl.contracts import ZERO, DecisionContext, Observation, PublicPlayer

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)
SEATS = {3: 0, 0: 1, 1: 2, 2: 3}


def visible(totals, lower=None, own=ZERO):
    bounds = lower or [ZERO] * 4
    return Observation(
        0,
        None,
        None,
        DecisionContext("PLAY_TURN", 0, 0, 1),
        tuple(PublicPlayer(i, 2, t, 0) for i, t in enumerate(totals)),
        own,
        (),
        (),
        (),
        0,
        (),
        tuple(_belief(i, lo, t) for i, (lo, t) in enumerate(zip(bounds, totals))),
    )


def test_hidden_steal_disclosure_and_seat_mapping():
    tracker = NativeHandForecast()
    view = visible((0, 1, 1, 0))
    rows = [("delta", 0, (1, 0, 0, 0, 1)), ("steal", 0, 1, -1)]
    start = tracker.attach(view, SEATS, [0, 2, ZERO, rows])
    assert start.hand_posterior.supply_probability([1], WOOD) == 0.5
    assert start.hand_posterior.supply_probability([1, 2], WOOD) == 1
    quote = [2, 3, ZERO, [("offer", 0, WOOD, ORE)]]
    later = tracker.attach(view, SEATS, quote)
    assert later.hand_posterior.supply_probability([1], WOOD) == 1
    assert later.hand_posterior.supply_probability([2], ORE) == 1
    assert later.beliefs is view.beliefs
    assert tracker.attach(view, SEATS, quote).hand_posterior == later.hand_posterior
    assert tracker.resyncs == 0


def test_gap_resumes_from_native_public_bounds_and_own_hand():
    tracker = NativeHandForecast()
    view = visible((1, 2, 0, 0), [WOOD, ORE, ZERO, ZERO], own=WOOD)
    assert tracker.attach(view, SEATS, None).hand_posterior is None
    result = tracker.attach(view, SEATS, [10, 10, WOOD, []])
    assert result.hand_posterior.supply_probability([1], ORE) == 1
    assert all(state[0] == WOOD for state in result.hand_posterior.states)
    assert tracker.resyncs == 1
    # Intermediate native discard menus contain hypothetical own hands.
    virtual = replace(view, hand=ZERO)
    assert tracker.attach(virtual, SEATS, [10, 10, WOOD, []]).hand_posterior is None
    assert tracker.resyncs == 1


def test_native_discard_and_explicit_reply_change_posterior():
    tracker = NativeHandForecast()
    view = visible((0, 2, 0, 0))
    stock = tracker.attach(
        view, SEATS, [0, 2, ZERO, [["delta", 0, (2, 0, 0, 0, 1)], ["discard", 0, 1]]]
    )
    assert 0 < stock.hand_posterior.supply_probability([1], ORE) < 1
    reply = tracker.attach(view, SEATS, [2, 3, ZERO, [["reply", 0, WOOD, ORE, False]]])
    assert reply.hand_posterior.supply_probability(
        [1], ORE
    ) < stock.hand_posterior.supply_probability([1], ORE)
    assert tracker.ledger.willingness[1][1] > 2
