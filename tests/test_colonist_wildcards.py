from dataclasses import replace

import pytest

from catan_bot.adapters.colonist.canvas_counter import counter_posted, counter_receipts
from catan_bot.adapters.colonist.canvas_ledger import _composer, _visible_offer
from catan_bot.adapters.colonist.canvas_turn import visible_offer_post
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.adapters.colonist.trade_terms import TradeBasket, TradePost, trade_posts
from catan_bot.adapters.errors import PerceptionError
from catan_bot.contracts import ZERO, Action, TradeOffer

WOOD = (1, 0, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)
BRICK = (0, 1, 0, 0, 0)
IDS = {"red": 0, "blue": 1}


def text(value):
    return {"kind": "text", "text": value}


def icon(value):
    return {"kind": "icon", "alt": value}


@pytest.mark.parametrize(
    ("give", "receive", "expected"),
    [
        ([("card_lumber", "1")], [("card_rescardback", "1")], (WOOD, ZERO, 0, 1)),
        ([("card_any_resource", "2")], [("card_ore", "1")], (ZERO, ORE, 2, 0)),
        (
            [("card_lumber", "1"), ("any-resource", "1")],
            [("card_ore", "1"), ("any-resource", "2")],
            (WOOD, ORE, 1, 2),
        ),
    ],
)
def test_wildcard_row_and_prefill_preserve_both_baskets(give, receive, expected):
    raw = {
        "proposer": "blue", "recipient": "red", "row_id": "r1",
        "partners": [], "give": give, "receive": receive, "counter": [[10, 20]],
    }
    for record in (_visible_offer(raw), _composer([raw])):
        assert (record.give, record.receive, record.give_any, record.receive_any) == expected
        assert not record.exact
    row = _visible_offer(raw)
    assert row.counter == (10, 20)
    assert row.concrete_offer(IDS) is None


@pytest.mark.parametrize(
    "receive", [[], [("any-resource", "0")], [("any-resource", "96")], [("card_unrecognized", "1")]],
)
def test_unreadable_baskets_cannot_authorize_trade(receive):
    raw = {"proposer": "blue", "partners": [], "give": [("card_lumber", "1")], "receive": receive}
    with pytest.raises(PerceptionError):
        _visible_offer(raw)


def test_verified_concrete_price_bridges_to_unmodified_trade_offer():
    row = _visible_offer({
        "proposer": "blue", "recipient": "red", "row_id": "r1", "partners": [],
        "give": [("card_lumber", "1")], "receive": [("card_ore", "1"), ("any-resource", "1")],
    })
    exact = (0, 1, 0, 0, 1)
    assert row.concrete_offer(IDS, visible_price=(WOOD, exact)) == TradeOffer("r1", 1, 0, WOOD, exact)
    assert row.concrete_offer(IDS, visible_price=(WOOD, ORE)) is None
    assert row.concrete_offer(IDS, visible_price=(WOOD, (0, 2, 0, 0, 0))) is None
    assert row.concrete_offer(IDS, visible_price=(ORE, exact)) is None
    assert row.concrete_offer(IDS, visible_price=(WOOD, (1, 0, 0, 0, 1))) is None
    assert replace(row, row_id=None).concrete_offer(IDS, visible_price=(WOOD, exact)) is None


def test_fresh_feed_keeps_open_offer_and_counter_separate_from_exact_receipts():
    anchor = {"tokens": [text("Bot rolled the dice")]}
    before = normalize_snapshot([anchor])
    after = normalize_snapshot([
        anchor,
        {"tokens": [text("Bot wants to give "), icon("Lumber"), text(" for "), icon("Any Resource")]},
        {"tokens": [
            text("Guest proposed counter offer to Bot, offering 2 ? for "),
            icon("Lumber"), icon("Ore"),
        ]},
        {"tokens": [text("Bot wants to give ? for ?")]},
        {"tokens": [
            text("Second Bot proposed counter offer to Guest, offering "),
            icon("Ore"), text(" for "), icon("Brick"),
        ]},
        {"tokens": [text("Bot wants to give "), icon("CardBack"), text(" for "), icon("Brick")]},
    ])
    assert trade_posts(before, after) == (
        TradePost("Bot", None, TradeBasket(WOOD), TradeBasket(ZERO, 1)),
        TradePost("Guest", "Bot", TradeBasket(ZERO, 2), TradeBasket((1, 0, 0, 0, 1))),
        TradePost("Bot", None, TradeBasket(ZERO, 1), TradeBasket(ZERO, 1)),
        TradePost("Second Bot", "Guest", TradeBasket(ORE), TradeBasket(BRICK)),
    )
    assert counter_receipts(before, after) == (("Second Bot", "Guest", ORE, BRICK),)
    assert not visible_offer_post(before, after, "Bot", Action("OFFER_TRADE", give=WOOD, receive=ORE))
    assert not counter_posted(before, after, Action("COUNTER_TRADE", give=BRICK, receive=WOOD), "Guest", "Bot")
    assert trade_posts(after, after) == ()
