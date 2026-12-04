from dataclasses import replace

from test_dynamic_trade_policy import EMPTY, ORE, TWO_ORE, WOOD, city_position

from colonist_rl.contracts import Action, Building, TradeOffer
from colonist_rl.dynamic_market import TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.v10_tempo_trade import TempoTradePolicy


class Stock:
    def __init__(self, winning=False):
        self.winning = winning

    def _safe(self, view):
        return self.winning

    def act(self, view):
        return view.legal_actions[0]


def site_with_pips(view, highest=True):
    pips = board_production(view.board).pips.sum(axis=1)
    return int(pips.argmax() if highest else pips.argmin())


def test_full_purchase_quotes_then_buys_the_funded_high_production_city():
    view = city_position(((1, 1, 0, 2, 1), TWO_ORE, TWO_ORE, TWO_ORE))
    site = site_with_pips(view)
    view = replace(view, buildings=(Building(site, 0),))
    history = TurnHistory(3)
    stock = Stock()
    candidate = TempoTradePolicy(stock)
    assert DynamicTradePolicy(stock).propose_quote(view, history).receive == ORE
    quote = candidate.propose_quote(view, history)
    assert quote.receive == TWO_ORE
    assert quote.give == (1, 1, 0, 0, 0)
    buy = Action("BUILD_CITY", target=site)
    end = Action("END_TURN")
    paid = replace(view, hand=(0, 0, 0, 2, 3), legal_actions=(end, buy))
    assert candidate.propose_quote(paid, TurnHistory(2)) is None
    assert candidate.act(paid) == buy
    assert candidate.act(paid) == end
    assert candidate.research_changes["funded_build_committed"] == 1


def test_certified_winning_move_survives_settlement_and_plan_is_turn_specific():
    view = city_position(((1, 1, 0, 2, 1), TWO_ORE, TWO_ORE, TWO_ORE))
    site = site_with_pips(view)
    view = replace(view, buildings=(Building(site, 0),))
    stock = Stock()
    candidate = TempoTradePolicy(stock)
    for later in (True, False):
        stock.winning = False
        candidate.propose_quote(view, TurnHistory(3))
        stock.winning = not later
        end = Action("END_TURN")
        menu = replace(
            view,
            hand=(0, 0, 0, 2, 3),
            legal_actions=(end, Action("BUILD_CITY", target=site)),
            context=replace(view.context, turn_number=view.context.turn_number + int(later)),
        )
        assert candidate.act(menu) == end
    assert candidate.propose_quote(view, TurnHistory(3)) is None


def test_direct_pricing_retained_for_low_production_and_late_games():
    v = city_position(((1, 1, 0, 2, 1), TWO_ORE, TWO_ORE, TWO_ORE))
    low = replace(v, buildings=(Building(site_with_pips(v, False), 0),))
    late = replace(
        v,
        players=tuple(
            replace(p, victory_points=7) if p.player_id == v.player_id else p for p in v.players
        ),
    )
    for view in (low, late):
        h = TurnHistory(3)
        assert TempoTradePolicy(Stock()).propose_quote(view, h) == DynamicTradePolicy(
            Stock()
        ).propose_quote(view, h)


def test_sale_refused_when_it_funds_the_leaders_city_without_funding_ours():
    v = city_position((ORE, (1, 0, 0, 2, 2), EMPTY, EMPTY), points=(4, 6, 3, 3))
    deal = TradeOffer("x", 1, 0, WOOD, ORE)
    accept = Action("ACCEPT_TRADE", offer_id="x")
    reject = Action("REJECT_TRADE", offer_id="x")
    v = replace(
        v,
        buildings=(Building(2, 0), Building(10, 1)),
        legal_actions=(accept, reject),
        context=replace(v.context, kind="TRADE_RESPONSE", turn_owner=1, offer=deal),
    )
    trader = TempoTradePolicy(Stock())
    assert trader.act(v) == reject
    assert trader.research_changes["leading_buyer_denied_point"] == 1
    trailing = replace(
        v, players=tuple(replace(p, victory_points=3) if p.player_id == 1 else p for p in v.players)
    )
    assert trader.act(trailing) == accept
