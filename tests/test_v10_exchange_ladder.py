from dataclasses import replace

from colonist_rl.dynamic_market import TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.v10_exchange_ladder import ExchangeLadder
from test_v10_adaptive_market import Stock, position


def test_ladder_keeps_a_last_direct_bid_and_preserves_winning_turns():
    view = position()
    market = ExchangeLadder(Stock())
    last = TurnHistory(1)
    assert market.propose_quote(view, last) == DynamicTradePolicy(Stock()).propose_quote(view, last)
    assert ExchangeLadder(Stock(True)).propose_quote(view, TurnHistory(3)) is None


def test_ladder_does_not_offer_pre_roll_or_repeat_rejected_terms():
    view = position()
    market = ExchangeLadder(Stock())
    assert market.propose_quote(replace(view, context=replace(view.context, has_rolled=False)), TurnHistory(3)) is None
    first = market.propose_quote(view, TurnHistory(3))
    assert first is not None
    rejected = frozenset((s, first.give, first.receive) for s in first.audience)
    second = market.propose_quote(view, TurnHistory(2, rejected, attempted=rejected))
    assert second != first
