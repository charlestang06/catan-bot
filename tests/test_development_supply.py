"""Public supply constraints across the live adapters and V9 economies."""

from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.contracts import Action, Building, PublicPlayer
from colonist_rl.dynamic_trade_policy import _Purchases
from colonist_rl.planner.exact_trade import development_purchase_available, spend_options
from colonist_rl.planner.v9_learned import COLUMNS, LocalEconomy
from colonist_rl.planner.v9_search import _cards
from colonist_rl.planner.v9_trade import _Economy
from colonist_rl.simulator import FourPlayerGame


@pytest.fixture
def view():
    v = FourPlayerGame().reset(7)
    return replace(
        v,
        players=tuple(PublicPlayer(i, 3, 3, 0) for i in range(4)),
        hand=(0, 0, 1, 1, 1),
        legal_actions=(Action("END_TURN"),),
    )


@pytest.mark.parametrize("remaining", [0, 1, 25, None])
def test_supply_is_shared_by_own_and_rival_economies(view, remaining):
    view = replace(view, development_cards_remaining=remaining)
    expected = remaining != 0
    for seat in range(4):
        local = LocalEconomy(view, seat, view.hand)
        assert (("BUY_DEVELOPMENT_CARD", None) in local.options) == expected
        perspective = replace(view, player_id=seat, legal_actions=())
        assert ("BUY_DEVELOPMENT_CARD" in spend_options(perspective)) == expected
        card_cost = (0, 0, 1, 1, 1)
        assert (card_cost in _Purchases(view, seat).recipes) == expected
        economy = _Economy(view, view.players[seat])
        assert any(tuple(cost) == card_cost for cost in economy.costs) == expected


def test_explicit_stock_overrides_incomplete_public_history_and_stale_menu(view):
    exhausted = replace(
        view, development_cards_remaining=0, legal_actions=(Action("BUY_DEVELOPMENT_CARD"),)
    )
    assert not development_purchase_available(exhausted)
    # A single known card remains purchasable even when public counts are incomplete.
    crowded = replace(
        view,
        players=tuple(replace(p, development_count=6) for p in view.players),
        development_cards_remaining=1,
    )
    assert development_purchase_available(crowded)
    unknown = replace(crowded, development_cards_remaining=None)
    assert not development_purchase_available(unknown)
    assert development_purchase_available(
        replace(unknown, legal_actions=(Action("BUY_DEVELOPMENT_CARD"),))
    )


def test_empty_deck_removes_only_dev_recipe_credit(view, monkeypatch):
    import colonist_rl.planner.v9_learned as learned

    empty = LocalEconomy(replace(view, development_cards_remaining=0), 0, view.hand).root
    full = LocalEconomy(replace(view, development_cards_remaining=1), 0, view.hand).root

    def coefficient(name):
        weights = np.zeros(len(COLUMNS))
        weights[COLUMNS.index(name)] = 1
        monkeypatch.setattr(learned, "model", lambda: weights)

    coefficient("dev_stock")
    assert full.value() == 1
    assert empty.value() == 0
    coefficient("held_development")
    assert replace(empty, cards=2).value() == 2
    coefficient("stock_SHEEP")
    assert empty.value() == 1
    coefficient("city_stock")
    assert empty.value(np.array((0, 0, 0, 2, 3))) == 1


def test_search_caps_future_draws_without_erasing_rival_held_cards(view):
    rivals = [replace(p, development_count=2) for p in view.players[1:]]
    view = replace(view, players=(view.players[0], *rivals), development=(0, 0, 0, 0, 0))
    for stock in (0, 1, 2):
        faces, knights, vp = _cards(replace(view, development_cards_remaining=stock), rivals)
        assert faces.shape[1] == stock
        assert knights.shape[1] == vp.shape[1] == 3
        assert np.any(knights + vp)


def test_exhausted_pieces_and_missing_sites_do_not_create_purchase_goals(view):
    view = replace(view, development_cards_remaining=0, buildings=(), roads=())
    assert spend_options(view) == {}
    # A city needs an existing settlement and a remaining city piece.
    view = replace(view, buildings=(Building(0, 0),))
    assert "BUILD_CITY" in spend_options(view)
    view = replace(view, players=(replace(view.players[0], cities_left=0), *view.players[1:]))
    assert "BUILD_CITY" not in spend_options(view)


def test_bank_shortage_does_not_create_phantom_trade_financing(view):
    view = replace(
        view,
        development_cards_remaining=0,
        buildings=(Building(0, 0),),
        players=tuple(replace(p, roads_left=0, settlements_left=0) for p in view.players),
    )
    hand = np.array((4, 0, 0, 2, 2))
    empty = _Purchases(replace(view, bank=(0,) * 5), 0)
    stocked = _Purchases(replace(view, bank=(19,) * 5), 0)
    assert stocked.evaluate(hand) > empty.evaluate(hand)


def test_simulator_exposes_public_supply_without_card_order():
    env = FourPlayerGame()
    view = env.reset(8)
    assert view.development_cards_remaining == 25
    assert view.bank is None
    env.game.state.development_listdeck.clear()
    env._refresh_actions()
    assert env.observe().development_cards_remaining == 0


@pytest.mark.parametrize("dynamic", [False, True])
@pytest.mark.parametrize("remaining", [0, 1, None])
def test_desktop_adapter_keeps_supply_and_legacy_receipts(dynamic, remaining, monkeypatch):
    from test_jsettlers_dynamic_worker import packet

    from colonist_rl.adapters.jsettlers import _Session
    from colonist_rl.adapters.jsettlers_market import DesktopMarketPolicy

    session = _Session("v9")
    worker = DesktopMarketPolicy(session) if dynamic else session
    seen = []
    policy = worker.market if dynamic else session.policy
    monkeypatch.setattr(policy, "act", lambda view: seen.append(view) or view.legal_actions[0])
    request = packet(41, board=True, propose=False)
    if not dynamic:
        request[22] = None
    if remaining is not None:
        request.append(remaining)
    assert worker.choose(request) == (0,)
    assert seen[0].development_cards_remaining == remaining


@pytest.mark.parametrize(
    "card,kind",
    [
        ("KNIGHT", "PLAY_KNIGHT_CARD"),
        ("YEAR_OF_PLENTY", "PLAY_YEAR_OF_PLENTY"),
        ("ROAD_BUILDING", "PLAY_ROAD_BUILDING"),
        ("MONOPOLY", "PLAY_MONOPOLY"),
    ],
)
def test_empty_deck_keeps_old_cards_playable(card, kind):
    from test_simulator import play_to_preroll

    from colonist_rl.planner.v9 import V9Policy

    env = FourPlayerGame()
    view = play_to_preroll(env)
    actor = view.player_id
    env.game.state.development_listdeck.clear()
    env.game.state.player_state[f"P{actor}_{card}_IN_HAND"] = 1
    env.game.state.player_state[f"P{actor}_{card}_OWNED_AT_START"] = True
    env._refresh_actions()
    view = env.observe()
    assert any(a.kind == kind for a in view.legal_actions)
    assert not any(a.kind == "BUY_DEVELOPMENT_CARD" for a in view.legal_actions)
    assert V9Policy().act(view) in view.legal_actions


def test_buying_last_card_stops_recipe_saving_but_keeps_the_card(view):
    economy = LocalEconomy(replace(view, development_cards_remaining=1), 0, view.hand)
    after = economy.options["BUY_DEVELOPMENT_CARD", None]
    assert after.cards == economy.root.cards + 1
    assert not after.development_available
    assert (
        LocalEconomy(replace(view, development_cards_remaining=2), 0, view.hand)
        .options["BUY_DEVELOPMENT_CARD", None]
        .development_available
    )


def test_empty_deck_keeps_sheep_and_wheat_settlement_use(view):
    from colonist_rl.contracts import Road

    # A bare owned road supplies a connected legal endpoint.
    view = replace(view, development_cards_remaining=0, buildings=(), roads=(Road(0, 0),))
    assert "BUILD_SETTLEMENT" in spend_options(view)
    assert (1, 1, 1, 1, 0) in _Purchases(view, 0).recipes


def test_rival_forecast_respects_empty_deck_with_incomplete_history(view):
    from colonist_rl.planner.rival_purchase import _deck_available, _menu

    for stock in (0, 1):
        observed = replace(view, development_cards_remaining=stock)
        assert _deck_available(observed) == bool(stock)
        assert ((0, 0, 1, 1, 1) in _menu(observed, 1)[0]) == bool(stock)


def test_no_remaining_purchase_goals_have_zero_readiness():
    from colonist_rl.planner.goal_trade import _readiness

    assert _readiness((0, 0, 1, 1, 1), []) == 0


def test_opening_economy_does_not_fund_empty_deck(view):
    from colonist_rl.planner.opening_portfolios import _economy

    buy, wait = Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")
    for stock, expected in ((0, wait), (1, buy)):
        observed = replace(view, development_cards_remaining=stock, legal_actions=(buy, wait))
        assert (
            _economy(observed, "knight_city", observed.players[0], observed.players[1:]) == expected
        )


def test_general_strategy_does_not_target_empty_deck(view):
    from colonist_rl.strategy_controller import _choose_economic

    buy, wait = Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")
    for stock, expected in ((0, wait), (1, buy)):
        observed = replace(view, development_cards_remaining=stock, legal_actions=(buy, wait))
        assert _choose_economic(observed, "finish") == expected


def test_monopoly_payoff_does_not_credit_buying_from_empty_deck():
    from test_monopoly_policy import _position

    from colonist_rl.planner.monopoly_policy import _payoff
    from colonist_rl.planner.race_to_ten import _PublicRace

    view = _position((0, 0, 1, 1, 1), ((0,) * 5,) * 3)
    hands = {b.player_id: b.lower for b in view.beliefs}
    bank = tuple(19 - sum(h[i] for h in hands.values()) for i in range(5))
    for stock in (0, 1):
        payoff = _payoff(
            _PublicRace(replace(view, development_cards_remaining=stock)), (), hands, bank, None
        )
        assert payoff.can_buy_development == bool(stock)


def test_opening_does_not_bank_trade_to_fund_an_exhausted_deck(view):
    from colonist_rl.planner.opening_portfolios import _economy
    from colonist_rl.strategy_controller import _choose_economic

    exchange = Action("MARITIME_TRADE", give=(2, 0, 0, 0, 0), receive=(0, 0, 1, 0, 0))
    wait = Action("END_TURN")
    view = replace(
        view, hand=(2, 0, 0, 1, 1), legal_actions=(exchange, wait), buildings=(), roads=()
    )
    for stock, expected in ((0, wait), (1, exchange)):
        observed = replace(view, development_cards_remaining=stock)
        assert (
            _economy(observed, "knight_city", observed.players[0], observed.players[1:]) == expected
        )
        assert _choose_economic(observed, "finish") == expected


def test_dynamic_policy_does_not_quote_for_an_unavailable_purchase(view):
    from colonist_rl.dynamic_market import TurnHistory
    from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
    from colonist_rl.planner.v9 import V9Policy

    view = replace(
        view,
        development_cards_remaining=0,
        context=replace(
            view.context, kind="PLAY_TURN", has_rolled=True, eligible_partners=(1, 2, 3)
        ),
        players=tuple(
            replace(p, roads_left=0, settlements_left=0, cities_left=0) for p in view.players
        ),
    )
    assert DynamicTradePolicy(V9Policy()).propose_quote(view, TurnHistory(remaining=3)) is None
