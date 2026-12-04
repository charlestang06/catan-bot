from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import EMPTY, ORE, WOOD, city_position

from colonist_rl.contracts import Building, TradeOffer
from colonist_rl.dynamic_market import Quote, QuoteRequest, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy, _public_hands
from colonist_rl.incoming_trade_risk import _bounded_hands
from colonist_rl.planner.v9_neural_value import NeuralEconomy
from colonist_rl.v10_market import V10MarketPolicy, _all_values, _market_samples, _sample_bounds


class Stock:
    def __init__(self, winning=False):
        self.winning = winning

    def _safe(self, view):
        return self.winning

    def act(self, view):
        return view.legal_actions[0]


def position():
    view = city_position(((2, 0, 0, 2, 2), (0, 2, 1, 2, 2), EMPTY, EMPTY))
    return replace(view, buildings=(Building(2, 0), Building(11, 1)))


def test_second_requested_card_retains_the_build_and_reserves_the_direct_price():
    view = position()
    player = V10MarketPolicy(Stock())
    direct = DynamicTradePolicy(Stock()).propose_quote(view, TurnHistory(3))
    quote = player.propose_quote(view, TurnHistory(3))
    assert direct == QuoteRequest((1,), (2, 0, 0, 0, 0), ORE)
    assert quote == QuoteRequest((1,), WOOD, (0, 1, 0, 0, 1))
    assert (np.array(view.hand) - quote.give + quote.receive >= (0, 0, 0, 2, 3)).all()
    declined = frozenset({(1, quote.give, quote.receive)})
    prior = player._weights(1).copy()
    feedback = TurnHistory(2, declined, attempted=declined)
    assert player.propose_quote(view, feedback) == direct
    assert player.research_changes == {"premium_in_place_of_direct": 1, "refusals_observed": 1}
    assert not np.array_equal(prior, player._weights(1))
    assert player.propose_quote(view, replace(feedback, remaining=1)) == direct
    assert player.research_changes["refusals_observed"] == 1
    assert player.propose_quote(view, replace(feedback, remaining=0)) is None


def test_only_new_matching_receipts_update_an_invited_partner_once():
    player = V10MarketPolicy(Stock())
    quote = QuoteRequest((1, 2), WOOD, ORE)
    predictions = {1: np.array((0.8, 0.5, 0.03)), 2: np.array((0.7, 0.5, 0.03))}
    player._last = (12, quote, predictions, {"old-match"})
    history = TurnHistory(
        2,
        settled=(
            TradeOffer("old-match", 0, 2, WOOD, ORE),
            TradeOffer("other-price", 0, 2, ORE, WOOD),
            TradeOffer("different-seat", 0, 3, WOOD, ORE),
            TradeOffer("current", 0, 1, WOOD, ORE),
        ),
    )
    prior = player._weights(1).copy()
    player._learn(12, history)
    assert player._weights(1)[0] > prior[0]
    np.testing.assert_equal(player._weights(2), prior)
    np.testing.assert_equal(player._weights(3), prior)
    player._learn(12, history)
    assert player.research_changes == {"consents_observed": 1}
    player._last = (12, quote, predictions, set())
    player._learn(13, history)
    assert player.research_changes == {"consents_observed": 1}


def test_turn_owner_inventory_finish_and_response_entitlements():
    view = position()
    policy = V10MarketPolicy(Stock())
    assert V10MarketPolicy(Stock(True)).propose_quote(view, TurnHistory(3)) is None
    for context in (
        replace(view.context, turn_owner=1),
        replace(view.context, actor=1),
        replace(view.context, has_rolled=False),
        replace(view.context, eligible_partners=()),
    ):
        assert policy.propose_quote(replace(view, context=context), TurnHistory(3)) is None
    assert policy.propose_quote(replace(view, hand=EMPTY), TurnHistory(3)) is None
    assert policy.act(view) is view.legal_actions[0]
    proposal = Quote(
        "current", view.context.version, view.context.turn_number, 0, (2, 1), WOOD, ORE
    )
    assert policy.choose_partner(view, proposal, (1,)) == 1
    assert policy.choose_partner(view, proposal, (1, 2)) == 2
    assert policy.choose_partner(view, proposal, (3,)) is None
    assert (
        policy.choose_partner(view, replace(proposal, version=proposal.version - 1), (1, 2)) is None
    )
    assert policy.choose_partner(view, replace(proposal, proposer=3), (1, 2)) is None


def test_public_hand_rank_decoder_matches_incumbent_for_missing_and_bounded_beliefs():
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
    for view in (position(), replace(position(), beliefs=())):
        observed = _market_samples(view)
        for seat in view.context.eligible_partners:
            np.testing.assert_array_equal(observed[seat], _public_hands(view, seat))


def test_one_neural_pass_matches_the_released_neural_price_including_last_development_card():
    view = replace(position(), development_cards_remaining=1)
    rng = np.random.default_rng(3813308)
    cases = [
        (NeuralEconomy(view, seat, view.hand), rng.integers(0, 7, (25, 5))) for seat in range(4)
    ]
    for actual, (seller, hands) in zip(_all_values(cases), cases):
        np.testing.assert_allclose(actual, [seller.price(h) for h in hands], rtol=0, atol=1e-13)


def test_last_submission_matches_pinned_direct_quotes_on_different_material_positions():
    rng = np.random.default_rng(17916)
    released = V10MarketPolicy(Stock())
    direct = DynamicTradePolicy(Stock())
    for i in range(24):
        view = city_position([tuple(map(int, h)) for h in rng.integers(0, 5, (4, 5))])
        if i % 2:
            view = replace(view, beliefs=())
        history = TurnHistory(1)
        assert released.propose_quote(view, history) == direct.propose_quote(view, history)
