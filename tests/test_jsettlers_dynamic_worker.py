import json
from io import StringIO
from pathlib import Path

import pytest

from colonist_rl.adapters.jsettlers import _Session, main
from colonist_rl.adapters.jsettlers_market import DesktopMarketPolicy
from colonist_rl.contracts import TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.negotiated_pricing import NegotiatedPricePolicy
from colonist_rl.planner.v9_presets import v9_market_type

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)
EMPTY = (0, 0, 0, 0, 0)
BOARD = json.loads((Path(__file__).parent / "fixtures/orange-practice-builds.json").read_text())


def packet(seq, *, board=False, turn=14, hand=WOOD, receipts=(), propose=True):
    # Native 2 placed first. Our seat 3 is seat 1 in the released policy's view.
    hands = [ORE, ORE, ORE, hand]
    players = [[i, 3, sum(h), 0, 14, 4, 4, 1, 0, False, False, h] for i, h in enumerate(hands)]
    return [
        [BOARD["tiles"], BOARD["ports"]] if board else None,
        3,
        2,
        10,
        "PLAY_TURN",
        seq,
        turn,
        3,
        True,
        False,
        0,
        0,
        None,
        players,
        hand,
        EMPTY,
        [],
        [],
        85,
        [["END_TURN", None, None, None, None, None, None]],
        propose,
        [],
        receipts,
    ]


@pytest.fixture
def worker(monkeypatch):
    # Exercise the actual stock request parser. Script only the price and the
    # selected menu index so that rotation, wire data and history are observable.
    monkeypatch.setenv("CATAN_PRACTICE_OPPONENT", "v8")
    session = _Session()
    return DesktopMarketPolicy(session)


def test_worker_v9_environment_alias_uses_discard_value_and_dynamic_market(monkeypatch, capsys):
    monkeypatch.setenv("CATAN_PRACTICE_OPPONENT", "v9")
    monkeypatch.setattr("sys.stdin", StringIO(json.dumps(packet(41, board=True, propose=False))))
    main()
    streams = capsys.readouterr()
    assert streams.out.strip() == "0"
    assert (
        "policy=DesktopMarketPolicy "
        "model=v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1"
        in streams.err
    )


def test_explicit_stock_v9_receives_its_directed_reply(monkeypatch):
    session = _Session("v9-directed")
    observed = []

    def reply(version, turn, seat, *, accepted):
        observed.append((version, turn, seat, accepted))
        return True

    monkeypatch.setattr(session.policy, "observe_trade_reply", reply)
    data = packet(41, board=True, propose=False)
    data[22] = [40, 14, 0, False]
    assert session.choose(data) == (0,)
    assert observed == [(40, 14, 2, False)]


@pytest.mark.parametrize("dynamic", [False, True])
def test_public_tabletop_bank_reaches_legacy_planner(dynamic, monkeypatch):
    session = _Session("v8")
    worker = DesktopMarketPolicy(session) if dynamic else session
    selected_policy = worker.market if dynamic else session.policy
    seen = []
    monkeypatch.setattr(
        selected_policy, "act", lambda view: seen.append(view) or view.legal_actions[0]
    )
    data = packet(41, board=True, propose=False)
    if not dynamic:
        data[22] = None
    bank = [18, 19, 19, 19, 16]
    data.extend((25, None, bank))
    assert worker.choose(data) == (0,)
    assert seen[0].bank == tuple(bank)

    data[25] = [18, 19, 19, 19, 20]
    with pytest.raises(ValueError, match="invalid public tabletop bank snapshot"):
        worker.choose(data)


@pytest.mark.parametrize("receipts", [[], [[41, 14, 0, 0]]], ids=["silence", "refusal"])
def test_desktop_prices_up_after_an_unsuccessful_city_offer(receipts):
    # Native 3 has a settlement and is one ore short of a city. Only native 0
    # holds ore. The native board and the visible cards stay fixed between offers.
    hand = (0, 2, 0, 2, 2)
    brick = (0, 1, 0, 0, 0)
    two_bricks = (0, 2, 0, 0, 0)
    first = packet(41, board=True, hand=hand)
    first[13] = [
        [i, 3, sum(cards), 0 if i == 3 else 7, 0, 0, 3, 0, 0, False, False, cards]
        for i, cards in enumerate((ORE, EMPTY, EMPTY, hand))
    ]
    first[16] = [[BOARD["tiles"][0][3][0], 3, 1]]
    original = DesktopMarketPolicy(_Session("v9-dynamic-control"), DynamicTradePolicy)
    negotiated = DesktopMarketPolicy(_Session("v9-negotiated"), NegotiatedPricePolicy)
    assert original.choose(first) == (-2, 1 << 0, *two_bricks, *ORE)
    assert negotiated.choose(first) == (-2, 1 << 0, *brick, *ORE)
    second = first.copy()
    second[0], second[5], second[22] = None, 42, receipts
    assert negotiated.choose(second) == (-2, 1 << 0, *two_bricks, *ORE)


@pytest.mark.parametrize("selector", ["v10-ladder", "v9-discard-value", "v10-pilot"])
def test_release_ladder_quotes_the_two_stocked_native_seats_and_observes_refusals(selector):
    ore_pair = (0, 0, 0, 0, 2)
    bricks = (0, 2, 0, 0, 0)
    first = packet(41, board=True, hand=ore_pair)
    first[13] = [
        [i, 3, sum(cards), 0 if i == 3 else 7, 0, 0, 3, 0, 0, False, False, cards]
        for i, cards in enumerate((bricks, bricks, EMPTY, ore_pair))
    ]
    worker = DesktopMarketPolicy(_Session(selector), v9_market_type(selector))
    expected = (-2, (1 << 0) | (1 << 1), *ORE, *bricks) if selector == "v10-ladder" else (0,)
    assert worker.choose(first) == expected
    second = first.copy()
    second[0], second[5], second[22] = None, 42, [[41, 14, 0, 0], [41, 14, 1, 0]]
    assert worker.choose(second) == (0,)


def test_correlated_replies_from_grouped_quotes_and_multiple_sales(worker, monkeypatch):
    histories = {}

    def prices(view, history):
        assert view.player_id == 1
        version = view.context.version
        histories[version] = history
        audience = {40: (0, 2, 3), 41: (2, 0), 42: (0,)}.get(version)
        return QuoteRequest(audience, WOOD, ORE) if audience else None

    monkeypatch.setattr(worker.market, "propose_quote", prices)
    assert worker.choose(packet(40, board=True)) == (-2, 7, *WOOD, *ORE)
    # Ignore messages for another sequence, turn, our own seat and a nonbinary reply.
    receipts = [
        [39, 14, 1, 0],
        [40, 13, 0, 0],
        [40, 14, 3, 1],
        [40, 14, 0, 2],
        [40, 14, 1, 0],
        [40, 14, 1, 0],
    ]
    assert worker.choose(packet(41, receipts=receipts)) == (-2, 5, *WOOD, *ORE)
    assert histories[41] == TurnHistory(
        2,
        frozenset({(3, WOOD, ORE)}),
        attempted=frozenset({(0, WOOD, ORE), (2, WOOD, ORE), (3, WOOD, ORE)}),
    )
    # Native 1 is outside the new audience. Native 0 accepts and a duplicate
    # acceptance from native 2 cannot produce another sale.
    receipts = [[41, 14, 1, 1], [41, 14, 0, 1], [41, 14, 2, 1], [41, 14, 2, 0]]
    next_hand = (2, 0, 0, 0, 1)
    assert worker.choose(packet(42, hand=next_hand, receipts=receipts)) == (-2, 4, *WOOD, *ORE)
    prior = TradeOffer("jsettlers-41", 1, 2, WOOD, ORE)
    assert histories[42] == TurnHistory(1, settled=(prior,))
    assert worker.choose(packet(43, hand=next_hand, receipts=[[42, 14, 2, 1]])) == (0,)
    # No fourth invitation is evaluated. A new turn restores the budget.
    assert 43 not in histories
    assert worker.choose(packet(50, turn=18, receipts=[[42, 14, 1, 0]])) == (0,)
    assert histories[50] == TurnHistory(3)


def test_delayed_refusal_uses_original_hand_and_silence_is_unknown(worker, monkeypatch):
    seen = []

    def prices(view, history):
        seen.append(history)
        return QuoteRequest((2, 3), WOOD, ORE) if len(seen) == 1 else None

    monkeypatch.setattr(worker.market, "propose_quote", prices)
    assert worker.choose(packet(17, board=True))[0] == -2
    assert worker.choose(packet(18, hand=(2, 0, 0, 0, 0), receipts=[[17, 14, 0, 0]])) == (0,)
    assert seen[-1] == TurnHistory(2)
    assert worker.choose(packet(19)) == (0,)
    assert seen[-1] == TurnHistory(
        2,
        frozenset({(2, WOOD, ORE)}),
        attempted=frozenset({(2, WOOD, ORE), (3, WOOD, ORE)}),
    )
    # A second game can reuse a native turn and a sequence without inheriting sales.
    assert worker.choose(packet(17, board=True)) == (0,)
    assert seen[-1] == TurnHistory(3)


@pytest.mark.parametrize(
    "bad_quote",
    [
        QuoteRequest((), WOOD, ORE),
        QuoteRequest((0, 0), WOOD, ORE),
        QuoteRequest((1,), WOOD, ORE),
        QuoteRequest((0, 4), WOOD, ORE),
        QuoteRequest((2,), ORE, WOOD),
        QuoteRequest((0,), WOOD, (0, 0, 0, 0, 3)),
    ],
)
def test_invalid_quote_falls_through_without_spending_invitation(worker, monkeypatch, bad_quote):
    def prices(view, history):
        assert history == TurnHistory(3)
        return bad_quote if view.context.version == 4 else QuoteRequest((0,), WOOD, ORE)

    monkeypatch.setattr(worker.market, "propose_quote", prices)
    assert worker.choose(packet(4, board=True)) == (0,)
    assert worker.choose(packet(5)) == (-2, 4, *WOOD, *ORE)


def test_incoming_trade_routes_the_original_menu_with_actor_relative_terms(worker, monkeypatch):
    def select(view):
        assert view.player_id == 1 and view.context.turn_owner == 2
        assert view.context.offer == TradeOffer("jsettlers-81", 2, 1, ORE, WOOD)
        assert view.context.offer.for_player(1) == (WOOD, ORE)
        return view.legal_actions[1]

    monkeypatch.setattr(worker.market.stock, "act", select)
    data = packet(81, board=True, propose=False)
    data[4], data[7], data[12] = "TRADE_RESPONSE", 0, [0, ORE, WOOD]
    data[19] = [
        [kind, None, None, None, None, None, None] for kind in ("REJECT_TRADE", "ACCEPT_TRADE")
    ]
    assert worker.choose(data) == (1,)

def test_v10_learns_from_native_receipts_across_turns_and_resets_for_new_game():
    worker = DesktopMarketPolicy(_Session("v10"), v9_market_type("v10"))
    ore_pair = (0, 0, 0, 0, 2)
    bricks = (0, 2, 0, 0, 0)
    first = packet(41, board=True, hand=ore_pair)
    first[13] = [
        [i, 3, sum(cards), 0 if i == 3 else 7, 0, 0, 3, 0, 0, False, False, cards]
        for i, cards in enumerate((bricks, bricks, EMPTY, ore_pair))
    ]
    assert worker.choose(first) == (-2, 3, *ORE, *bricks)
    receipts = [[41, 14, 0, 0], [41, 14, 0, 0]]
    worker.choose(packet(42, turn=18, receipts=receipts, propose=False))
    assert worker.market._offset(2) == pytest.approx(-0.32)
    assert worker.market._offset(3) == 0
    worker.choose(packet(45, turn=18, propose=False))
    assert worker.market._offset(2) == pytest.approx(-0.32)
    worker.choose(packet(51, board=True, propose=False))
    assert worker.market._offset(2) == 0
