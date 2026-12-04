from dataclasses import replace

import numpy as np
import pytest
from test_dynamic_trade_policy import EMPTY, ORE, WOOD, city_position

from colonist_rl.contracts import TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory, TurnLedger
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.negotiated_pricing import NegotiatedPricePolicy, _round, _select_price
from colonist_rl.planner.policy import PlannerPolicy

BRICK = (0, 1, 0, 0, 0)
TWO_BRICK = (0, 2, 0, 0, 0)


@pytest.mark.parametrize("sellers", [1, 2, 3])
def test_probe_funds_same_city_with_one_card_and_only_invites_original_sellers(sellers):
    hands = [(0, 2, 0, 2, 2)] + [ORE] * sellers + [EMPTY] * (3 - sellers)
    view = city_position(hands)
    stock = PlannerPolicy()
    full = DynamicTradePolicy(stock).propose_quote(view, TurnHistory(3))
    policy = NegotiatedPricePolicy(stock)
    probe = policy.propose_quote(view, TurnHistory(3))
    assert full == QuoteRequest(tuple(range(1, sellers + 1)), TWO_BRICK, ORE)
    assert probe == QuoteRequest(full.audience, BRICK, ORE)
    assert policy.propose_quote(view, TurnHistory(1)) == full


@pytest.mark.parametrize("rejected", [True, False])
def test_failed_mixed_price_probe_does_not_spend_next_slot_testing_other_singleton(rejected):
    view = city_position(((1, 1, 0, 2, 2), ORE, EMPTY, EMPTY))
    policy = NegotiatedPricePolicy(PlannerPolicy())
    ledger = TurnLedger()
    first = policy.propose_quote(view, ledger.history_for(view))
    assert first == QuoteRequest((1,), WOOD, ORE)
    token = ledger.submitted(view, first)
    if rejected:
        ledger.decline(token, 1, first.give, first.receive)
    assert policy.propose_quote(view, ledger.history_for(view)) == QuoteRequest(
        (1,), (1, 1, 0, 0, 0), ORE
    )
    assert bool(ledger.history_for(view).declined) == rejected
    next_turn = replace(
        view, context=replace(view.context, turn_number=view.context.turn_number + 1)
    )
    assert policy.propose_quote(next_turn, ledger.history_for(next_turn)) == first


def test_partial_purchase_needs_one_submission_after_premium_fallback():
    view = city_position(((0, 3, 0, 2, 1), ORE, ORE, EMPTY))
    policy = NegotiatedPricePolicy(PlannerPolicy())
    assert policy.propose_quote(view, TurnHistory(3)) == QuoteRequest((1, 2), BRICK, ORE)
    premium = QuoteRequest((1, 2), TWO_BRICK, ORE)
    assert policy.propose_quote(view, TurnHistory(2)) == premium
    assert DynamicTradePolicy(policy.stock).propose_quote(view, TurnHistory(2)) == premium


def test_do_not_probe_an_inverse_or_change_an_ordinary_one_card_quote():
    policy = NegotiatedPricePolicy(PlannerPolicy())
    view = city_position(((0, 2, 0, 2, 2), ORE, EMPTY, EMPTY))
    settled = TradeOffer("last", 0, 2, ORE, BRICK)
    assert policy.propose_quote(view, TurnHistory(2, settled=(settled,))) == QuoteRequest(
        (1,), TWO_BRICK, ORE
    )
    view = city_position(((1, 0, 0, 2, 2), ORE, EMPTY, EMPTY))
    assert policy.propose_quote(view, TurnHistory(3)) == QuoteRequest((1,), WOOD, ORE)


def test_round_uses_conditional_residual_not_two_independent_chances_per_seller():
    at_first, _, bounds = _round((0.4,), (1,), (0,), (0,))
    at_second, _, _ = _round((0.6,), (1,), (0,), bounds)
    assert (at_first, at_second) == pytest.approx((0.4, 0.2))
    assert _round((0.3,), (1,), (0,), bounds)[0] == pytest.approx(0)
    # The premium also reaches a second, previously unasked seller. Check both
    # the independent-seller and the common-threshold components analytically.
    cheap, _, bounds = _round((0.4, 0.1), (1, 1), (0,), (0, 0))
    premium, _, _ = _round((0.6, 0.3), (1, 1), (0, 1), bounds)
    assert cheap + premium == pytest.approx(0.7 * (1 - 0.4 * 0.7) + 0.3 * 0.6)


def test_poor_acceptance_or_high_rival_benefit_keeps_the_premium_now():
    premium = QuoteRequest((1,), TWO_BRICK, ORE)
    single = QuoteRequest((1,), BRICK, ORE)
    for chance, gain in ((0.001, 1.1), (0.8, -0.1)):
        odds = np.array([[0.9], [chance]])
        values = np.array([[1.0], [gain]])
        assert _select_price(premium, (premium, single), odds, values, values[0]) == premium


def test_certified_winner_never_posts_a_probe():
    class WinningStock:
        def _safe(self, view):
            return True

    view = city_position(((0, 2, 0, 2, 2), ORE, ORE, EMPTY))
    assert NegotiatedPricePolicy(WinningStock()).propose_quote(view, TurnHistory(3)) is None
