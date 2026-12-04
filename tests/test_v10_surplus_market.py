from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.v10_surplus_market import _BASKETS

from test_negotiated_pricing import city_position


def test_sale_baskets_can_cross_the_public_market_boundary():
    for basket in _BASKETS:
        quote = QuoteRequest((1,), basket.give, basket.receive)
        assert sum(quote.give) == 1 and sum(quote.receive) == 2
        assert not any(g and r for g, r in zip(quote.give, quote.receive, strict=True))


def test_surplus_proposer_obeys_isolated_budget_and_quote_menu():
    view = city_position(((1,1,0,2,1),(0,0,0,0,2),(0,0,0,0,2),(0,0,0,0,2)))
    policy = dynamic_v9_player("v10-surplus")
    assert policy.propose_quote(view, TurnHistory(0)) is None
    quote = policy.propose_quote(view, TurnHistory(3))
    assert quote is not None and set(quote.audience) <= set(view.context.eligible_partners)
