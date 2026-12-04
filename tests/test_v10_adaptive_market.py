from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import EMPTY, ORE, WOOD, city_position

from colonist_rl.contracts import Building, TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v9_neural_value import NeuralEconomy
from colonist_rl.v10_adaptive_market import AdaptiveMarketPolicy, _value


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


def test_price_estimator_matches_the_actual_neural_reply_value_on_solvable_hands():
    view = position()
    seller = NeuralEconomy(view, 1, np.zeros(5))
    hands = np.array([(1, 1, 1, 1, 0), (2, 0, 2, 2, 3), (0, 2, 1, 1, 0)])
    np.testing.assert_allclose(_value(seller, hands), [seller.price(h) for h in hands], atol=1e-10)


def test_first_request_keeps_the_city_financed_and_asks_for_surplus_then_uses_direct_fallback():
    view = position()
    candidate = AdaptiveMarketPolicy(Stock())
    direct = DynamicTradePolicy(Stock()).propose_quote(view, TurnHistory(3))
    quote = candidate.propose_quote(view, TurnHistory(3))
    assert direct == QuoteRequest((1,), (2, 0, 0, 0, 0), ORE)
    assert quote == QuoteRequest((1,), WOOD, (0, 1, 0, 0, 1))
    assert (np.array(view.hand) - quote.give + quote.receive >= (0, 0, 0, 2, 3)).all()
    declined = frozenset({(1, quote.give, quote.receive)})
    before = candidate._weights(1).copy()
    assert candidate.propose_quote(view, TurnHistory(2, declined, attempted=declined)) == direct
    assert candidate.research_changes["refusals_observed"] == 1
    assert not np.array_equal(candidate._weights(1), before)
    assert candidate.propose_quote(view, TurnHistory(1, declined, attempted=declined)) == direct
    assert candidate.research_changes["refusals_observed"] == 1


def test_updates_willing_partner_only_from_visible_receipts():
    p = AdaptiveMarketPolicy(Stock())
    q = QuoteRequest((1, 2), WOOD, ORE)
    predictions = {1: np.array((0.8, 0.5, 0.03)), 2: np.array((0.7, 0.5, 0.03))}
    p._last = (12, q, predictions, set())
    prior = p._weights(1).copy()
    sale = TradeOffer("offer-12", 0, 1, WOOD, ORE)
    p._learn(12, TurnHistory(2, settled=(sale,)))
    assert p._weights(1)[0] > prior[0]
    np.testing.assert_equal(p._weights(2), prior)
    p._learn(12, TurnHistory(1, settled=(sale,)))
    assert p.research_changes["consents_observed"] == 1


def test_preserves_certain_win_and_reserves_last_quote_for_the_stock_player():
    view = position()
    assert AdaptiveMarketPolicy(Stock(True)).propose_quote(view, TurnHistory(3)) is None
    h = TurnHistory(1)
    assert AdaptiveMarketPolicy(Stock()).propose_quote(view, h) == DynamicTradePolicy(
        Stock()
    ).propose_quote(view, h)
    wrong_turn = replace(view, context=replace(view.context, turn_owner=1))
    assert AdaptiveMarketPolicy(Stock()).propose_quote(wrong_turn, TurnHistory(3)) is None
