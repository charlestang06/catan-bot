from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import CITY, EMPTY, ORE, TWO_ORE, WOOD, city_position

from colonist_rl.contracts import Building, TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.v10_portfolio_market import PortfolioMarket, _cycles, _production


class Stock:
    def __init__(self, winning=False):
        self.winning = winning

    def _safe(self, view):
        return self.winning


def test_invests_before_a_city_is_funded_preserving_a_direct_fallback():
    view = city_position(((2, 0, 0, 0, 0), (0, 0, 0, 0, 4), EMPTY, EMPTY))
    view = replace(view, buildings=(Building(2, 0), Building(11, 1)))
    fresh = TurnHistory(3)
    assert DynamicTradePolicy(Stock()).propose_quote(view, fresh) is None
    policy = PortfolioMarket(Stock())
    assert policy.propose_quote(view, fresh) == QuoteRequest((1,), WOOD, TWO_ORE)
    assert not (np.array(view.hand) - WOOD + TWO_ORE >= CITY).all()
    assert policy.propose_quote(view, TurnHistory(2)) is None
    assert PortfolioMarket(Stock()).propose_quote(view, TurnHistory(1)) is None
    assert PortfolioMarket(Stock(True)).propose_quote(view, fresh) is None
    committed = city_position(((1, 0, 0, 2, 2), ORE, EMPTY, EMPTY))
    assert policy.propose_quote(committed, TurnHistory(1)) == DynamicTradePolicy(
        Stock()
    ).propose_quote(committed, TurnHistory(1))


def test_never_invites_impossible_or_already_attempted_seller_or_reverses_part_of_an_exchange():
    view = city_position(((2, 0, 0, 0, 0), (0, 0, 0, 0, 4), EMPTY, EMPTY))
    view = replace(view, buildings=(Building(2, 0), Building(11, 1)))
    ignored = frozenset({(1, WOOD, TWO_ORE), (1, WOOD, ORE)})
    assert PortfolioMarket(Stock()).propose_quote(view, TurnHistory(2, attempted=ignored)) is None
    previous = TradeOffer("q0", 0, 3, ORE, (1, 1, 0, 0, 0))
    assert _cycles(WOOD, TWO_ORE, (previous,))
    assert PortfolioMarket(Stock()).propose_quote(view, TurnHistory(3, settled=(previous,))) is None


def test_rotation_respects_robber_city_yield_and_turn_order():
    view = city_position(((2, 0, 0, 0, 0), (0, 0, 0, 0, 4), EMPTY, EMPTY))
    tile = next(t for t in view.board.tiles if t.number == 8)
    a, b = view.board.tile_vertices[tile.id][::3]
    view = replace(view, buildings=(Building(a, 0, 2), Building(b, 1, 1)), robber_tile=tile.id)
    blocked = _production(view)
    desert = next(t.id for t in view.board.tiles if not t.number)
    unblocked = _production(replace(view, robber_tile=desert))
    assert (unblocked[0] - blocked[0]).sum() == 10
    assert 0 <= (unblocked[1] - blocked[1]).sum() <= 5
    assert not unblocked[2].any()


def test_single_request_when_seller_has_only_one_ore_and_the_city_still_needs_two():
    view = city_position(((0, 0, 1, 2, 0), (0, 0, 1, 1, 1), EMPTY, EMPTY))
    view = replace(view, buildings=(Building(2, 0), Building(11, 1)))
    assert DynamicTradePolicy(Stock()).propose_quote(view, TurnHistory(3)) is None
    assert PortfolioMarket(Stock()).propose_quote(view, TurnHistory(3)) == QuoteRequest(
        (1,), (0, 0, 1, 0, 0), ORE
    )
