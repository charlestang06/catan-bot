from dataclasses import replace

import pytest
from test_dynamic_trade_policy import EMPTY, ORE, TWO_ORE, WOOD, city_position

from colonist_rl.contracts import Action, Building, TradeOffer
from colonist_rl.dynamic_market import Quote, QuoteRequest, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.dynamic_play import Negotiation
from colonist_rl.v10_market import ExchangeLadder, OpponentLadder

TWO_BRICK = (0, 2, 0, 0, 0)


class Stock:
    def __init__(self, winning=False):
        self.winning = winning

    def _safe(self, view):
        return self.winning

    def act(self, view):
        return view.legal_actions[0]


def market_position(buyer, seller_one, seller_two=EMPTY, points=(3, 3, 3, 3)):
    view = city_position((buyer, seller_one, seller_two, EMPTY), points=points)
    return replace(view, buildings=(Building(2, 0), Building(11, 1), Building(45, 2)))


def test_last_invitation_uses_direct_price_when_available_and_premium_otherwise():
    policy = ExchangeLadder(Stock())
    last = TurnHistory(1)
    view = market_position((2, 0, 0, 2, 2), (0, 2, 1, 2, 2))
    direct = DynamicTradePolicy(Stock()).propose_quote(view, last)
    assert direct == QuoteRequest((1,), (2, 0, 0, 0, 0), ORE)
    assert policy.propose_quote(view, last) == direct
    assert not policy.research_changes
    view = market_position((2, 0, 0, 0, 0), TWO_BRICK)
    assert DynamicTradePolicy(Stock()).propose_quote(view, last) is None
    assert policy.propose_quote(view, last) == QuoteRequest((1,), WOOD, TWO_BRICK)
    assert policy.research_changes == {"premium_sale": 1}
    assert policy.propose_quote(view, TurnHistory(0)) is None


@pytest.mark.parametrize("field", ["attempted", "declined"])
def test_rejections_apply_to_each_addressed_seller_and_exact_terms(field):
    view = market_position(TWO_ORE, TWO_BRICK, TWO_BRICK)
    first = QuoteRequest((1, 2), ORE, TWO_BRICK)
    policy = ExchangeLadder(Stock())
    assert policy.propose_quote(view, TurnHistory(3)) == first
    declined = frozenset((seat, ORE, TWO_BRICK) for seat in (1,))
    assert policy.propose_quote(view, TurnHistory(2, **{field: declined})) == replace(
        first, audience=(2,)
    )
    all_seen = declined | {(2, ORE, TWO_BRICK)}
    assert policy.propose_quote(view, TurnHistory(1, **{field: all_seen})) is None


def test_payable_stock_prevents_inviting_an_empty_seller_or_promising_spent_resources():
    policy = ExchangeLadder(Stock())
    view = market_position(TWO_ORE, TWO_BRICK, EMPTY)
    assert policy.propose_quote(view, TurnHistory(3)) == QuoteRequest((1,), ORE, TWO_BRICK)
    unavailable = replace(view, context=replace(view.context, eligible_partners=(2, 3)))
    assert policy.propose_quote(unavailable, TurnHistory(3)) is None
    assert policy.propose_quote(replace(view, hand=EMPTY), TurnHistory(3)) is None
    previous = TradeOffer("earlier", 0, 2, TWO_BRICK, ORE)
    assert policy.propose_quote(view, TurnHistory(2, settled=(previous,))) is None


def test_seller_who_can_purchase_the_winning_city_is_excluded():
    seller = (0, 2, 0, 2, 2)
    view = market_position(TWO_ORE, seller, seller)
    quote = QuoteRequest((1, 2), ORE, TWO_BRICK)
    assert ExchangeLadder(Stock()).propose_quote(view, TurnHistory(3)) == quote
    close = market_position(TWO_ORE, seller, seller, points=(3, 9, 3, 3))
    assert ExchangeLadder(Stock()).propose_quote(close, TurnHistory(3)) == replace(
        quote, audience=(2,)
    )


def test_guaranteed_own_win_and_foreign_or_forced_turns_yield_no_sale():
    view = market_position(TWO_ORE, TWO_BRICK)
    assert ExchangeLadder(Stock(True)).propose_quote(view, TurnHistory(3)) is None
    policy = ExchangeLadder(Stock())
    for change in (
        {"actor": 1},
        {"turn_owner": 1},
        {"has_rolled": False},
        {"free_roads": 1},
        {"discard_remaining": 1},
        {"eligible_partners": ()},
    ):
        blocked = replace(view, context=replace(view.context, **change))
        assert policy.propose_quote(blocked, TurnHistory(3)) is None
    assert policy.act(view) is view.legal_actions[0]


def test_partner_selection_enforces_audience_willingness_and_current_version():
    view = market_position(TWO_ORE, TWO_BRICK, TWO_BRICK)
    policy = ExchangeLadder(Stock())
    quote = Quote("q", view.context.version, view.context.turn_number, 0, (2, 1), ORE, TWO_BRICK)
    assert policy.choose_partner(view, quote, (1, 2)) == 2
    assert policy.choose_partner(view, quote, (1,)) == 1
    assert policy.choose_partner(view, quote, (3,)) is None
    assert policy.choose_partner(view, replace(quote, version=quote.version - 1), (2,)) is None
    assert policy.choose_partner(view, replace(quote, proposer=1), (2,)) is None

def test_individualized_ladder_learns_only_from_rejection_and_settlement():
    view = market_position(TWO_ORE, TWO_BRICK, TWO_BRICK)
    plain = ExchangeLadder(Stock())
    policy = OpponentLadder(Stock())
    history = TurnHistory(3)
    initial = policy.propose_quote(view, history)
    assert initial == plain.propose_quote(view, history)

    quote = Quote("q", view.context.version, view.context.turn_number, 0, (1, 2, 3), ORE, TWO_BRICK)

    class ReplyMarket:
        active = quote

        def respond(self, quote, seat, action):
            return None

        def willing(self, quote):
            return [1, 3]

        def select(self, quote, proposer, partner):
            assert partner == 1
            self.active = None
            return object()

    negotiation = Negotiation.__new__(Negotiation)
    negotiation.market = ReplyMarket()
    negotiation.quote = quote
    negotiation.policy = policy
    negotiation.owner_view = view
    negotiation._order = [3, 2, 1]
    negotiation.replies = []
    negotiation.paid = None
    negotiation.respond(Action("ACCEPT_TRADE"))
    assert policy._offset(3) == 0
    negotiation.respond(Action("REJECT_TRADE"))
    negotiation.respond(Action("ACCEPT_TRADE"))
    assert policy._offset(1) > 0 > policy._offset(2)
    assert policy._offset(3) == 0
    later = replace(view, context=replace(view.context, turn_number=quote.turn + 4))
    assert policy.propose_quote(later, history).audience[0] == 1
    assert policy.propose_quote(later, TurnHistory(1)) == plain.propose_quote(later, TurnHistory(1))
