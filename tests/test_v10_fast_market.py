from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import EMPTY, city_position
from test_v10_adaptive_market import Stock, position

from colonist_rl.contracts import TradeOffer
from colonist_rl.dynamic_market import TurnHistory
from colonist_rl.dynamic_trade_policy import _public_hands
from colonist_rl.incoming_trade_risk import _bounded_hands
from colonist_rl.planner.v9_learned import LocalEconomy
from colonist_rl.v10_adaptive_market import AdaptiveMarketPolicy, _value
from colonist_rl.v10_fast_market import (
    FastAdaptiveMarket,
    _all_values,
    _market_samples,
    _sample_bounds,
)


def test_direct_eight_rank_decoder_is_identical_to_subsampling_full_v9_support():
    rng = np.random.default_rng(293871)
    for _ in range(90):
        lo = tuple(map(int, rng.integers(0, 3, 5)))
        hi = tuple(int(h) + i for i, h in zip(lo, rng.integers(0, 8, 5)))
        total = int(rng.integers(max(0, sum(lo) - 2), sum(hi) + 3))
        original = _bounded_hands(lo, hi, total)
        n = min(8, len(original))
        selected = [original[(2 * i + 1) * len(original) // (2 * n)] for i in range(n)]
        np.testing.assert_array_equal(
            _sample_bounds(lo, hi, total), np.asarray(selected).reshape(-1, 5)
        )
    view = replace(position(), beliefs=())
    public = _market_samples(view)
    for s in view.context.eligible_partners:
        np.testing.assert_array_equal(public[s], _public_hands(view, s))


def test_one_neural_pass_matches_every_afterstate_including_last_dev_card():
    view = replace(position(), development_cards_remaining=1)
    rng = np.random.default_rng(3813308)
    packets = [(LocalEconomy(view, i, view.hand), rng.integers(0, 7, (25, 5))) for i in range(4)]
    for actual, (state, h) in zip(_all_values(packets), packets):
        np.testing.assert_allclose(actual, _value(state, h), atol=1e-13, rtol=0)


def test_same_quotes_learning_and_fallbacks_on_real_refusals_and_sales():
    view = position()
    ref, fast = AdaptiveMarketPolicy(Stock()), FastAdaptiveMarket(Stock())
    pos = fast._position
    for turn in range(3):
        view = replace(
            view, context=replace(view.context, turn_number=view.context.turn_number + 1)
        )
        history = TurnHistory(3)
        a, b = (p.propose_quote(view, history) for p in (ref, fast))
        assert a == b and a is not None
        assert fast._position is not pos
        pos = fast._position
        if turn % 2:
            sale = TradeOffer(str(turn), view.player_id, a.audience[0], a.give, a.receive)
            history = TurnHistory(2, settled=(sale,))
        else:
            declined = frozenset((s, a.give, a.receive) for s in a.audience)
            history = TurnHistory(2, declined, attempted=declined)
        assert ref.propose_quote(view, history) == fast.propose_quote(view, history)
        assert pos is fast._position
        for s in a.audience:
            np.testing.assert_allclose(ref._weights(s), fast._weights(s), rtol=1e-13, atol=1e-14)
        assert ref.research_changes == fast.research_changes
    funded = city_position(((0, 0, 0, 2, 3), EMPTY, EMPTY, EMPTY))
    assert FastAdaptiveMarket(Stock(True)).propose_quote(funded, TurnHistory(3)) is None


def test_last_quote_and_successive_different_material_positions_keep_pinned_ranking():
    rng = np.random.default_rng(17916)
    ref, fast = AdaptiveMarketPolicy(Stock()), FastAdaptiveMarket(Stock())
    for i in range(24):
        hands = [tuple(map(int, h)) for h in rng.integers(0, 5, (4, 5))]
        view = city_position(hands)
        if i % 2:
            view = replace(view, beliefs=())
        h = TurnHistory(1)
        assert ref.propose_quote(view, h) == fast.propose_quote(view, h)
