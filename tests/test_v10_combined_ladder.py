from dataclasses import replace

from colonist_rl.contracts import Action, Building
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_identity, dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v10_stratified_search import StratifiedSearchPlanner
from colonist_rl.v10_competing_sellers import CompetitiveSeller
from colonist_rl.v10_exchange_ladder import ExchangeLadder
from colonist_rl.v10_market_strategy import CompetitiveLadderMarket
from test_dynamic_trade_policy import EMPTY, ORE, TWO_ORE, city_position


SELECTOR = "v10-ladder-stratified-seller"


def test_factory_uses_each_mechanism_once_and_retains_the_ladder_control():
    player = dynamic_v9_player(SELECTOR)
    assert type(player) is CompetitiveLadderMarket
    assert type(player.stock) is StratifiedSearchPlanner
    assert player.propose_quote.__func__ is ExchangeLadder.propose_quote
    assert player.act.__func__ is CompetitiveSeller.act
    assert player.choose_partner is DynamicTradePolicy.choose_partner
    prefix = "v9-neural-economic-value+robber-forecast+discard-value"
    assert dynamic_v9_identity(SELECTOR) == (
        prefix + "+stratified-economic-search+multi-offer-premium-ladder+competing-sellers"
    )
    assert dynamic_v9_identity("v10-ladder-market") == prefix + "+multi-offer-premium-ladder"


def test_selling_and_bidding_share_one_counter_within_each_seat(monkeypatch):
    bricks = (0, 2, 0, 0, 0)
    view = city_position((TWO_ORE, bricks, EMPTY, EMPTY))
    view = replace(view, buildings=(Building(2, 0), Building(11, 1)))
    player = dynamic_v9_player(SELECTOR)
    other_seat = dynamic_v9_player(SELECTOR)
    assert player.propose_quote(view, TurnHistory(3)) == QuoteRequest((1,), ORE, bricks)
    assert player.research_changes == {"premium_sale": 1}
    assert player.act(view) == Action("END_TURN")
    # Force a different incoming reply after the real outgoing price to test counter ownership.
    decline = Action("REJECT_TRADE", offer_id="quote")
    accept = Action("ACCEPT_TRADE", offer_id="quote")
    monkeypatch.setattr(player.stock, "act", lambda _: decline)
    monkeypatch.setattr("colonist_rl.v10_competing_sellers.competitive_reply", lambda v, a: accept)
    response = replace(
        view, context=replace(view.context, kind="TRADE_RESPONSE"), legal_actions=(decline, accept)
    )
    assert player.act(response) is accept
    assert player.research_changes == {"premium_sale": 1, "competition_to_ACCEPT_TRADE": 1}
    assert not other_seat.research_changes
