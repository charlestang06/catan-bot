"""The idle withdrawal check can run just after a live price was seen."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from catan_bot.adapters.colonist import canvas_market
from catan_bot.adapters.colonist.canvas_counter import TAKE_COUNTER
from catan_bot.adapters.colonist.canvas_ledger import CanvasOffer, CanvasPlayer
from catan_bot.adapters.colonist.canvas_market import CanvasMarket
from catan_bot.adapters.colonist.logs import normalize_snapshot
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import ZERO, Action, DecisionContext, Observation, PublicPlayer, TradeOffer
from catan_bot.dynamic_market import QuoteRequest

WOOD = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
ORE = (0, 0, 0, 0, 1)


@pytest.fixture
def live(monkeypatch):
    state = SimpleNamespace(now=0.0, choices=[], accept=True)
    monkeypatch.setattr(canvas_market, "monotonic", lambda: state.now)
    ids = {"red": 0, "blue": 1, "green": 2, "orange": 3}
    view = Observation(
        player_id=0,
        board=BoardSpec.standard(),
        rules=RulesConfig.standard(),
        context=DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True, eligible_partners=(1, 2, 3)),
        players=tuple(PublicPlayer(i, 2, 1, 0) for i in range(4)),
        hand=WOOD,
        development=ZERO,
        buildings=(),
        roads=(),
        robber_tile=0,
        legal_actions=(Action("END_TURN"),),
    )
    parent = CanvasOffer("red", WOOD, BRICK, (), row_id="row-1")
    ledger = SimpleNamespace(
        players=tuple(
            CanvasPlayer(color, seat == 0, 2, 1, 0, 0, 0, name=color) for color, seat in ids.items()
        ),
        feed=normalize_snapshot(()),
        offers=(parent,),
    )

    def buyer(view, quote, willing, revisions):
        state.choices.append((willing, revisions))
        if state.accept:
            return revisions[0] if revisions else quote.for_seat(willing[-1])
        return None

    market = CanvasMarket(SimpleNamespace(version="v13.1", choose_visible_deal=buyer))
    market.proposal = QuoteRequest((1, 2, 3), WOOD, BRICK)
    market.posted(view, Action("OFFER_TRADE", give=WOOD, receive=BRICK), parent, feed=ledger.feed)

    def observe(now, *colors):
        state.now = now
        ledger.offers = (
            replace(parent, willing=tuple((color, (i, 1)) for i, color in enumerate(colors))),
        )
        return market.select_live_deal(view, ledger, ids)

    state.observe, state.market = observe, market
    return state


def test_unanswered_invitation_stays_open_for_eight_seconds(live):
    assert live.observe(7.99) is None
    assert not live.market.withdrawable()
    live.now = 8.0
    assert live.market.withdrawable()
    assert not live.choices


def test_one_second_of_continuous_willingness_uses_current_partner(live):
    assert live.observe(2, "blue") is None
    assert live.observe(2.9, "green") is None
    assert live.observe(3.5, "green") is None
    assert not live.choices
    action, point = live.observe(4, "green")
    assert action.kind == "FINALIZE_TRADE" and action.partner == 2 and point == (0, 1)
    assert live.choices == [((2,), ())]


def test_early_pass_keeps_other_replies_open_and_uses_new_menu(live):
    live.accept = False
    assert live.observe(1, "blue") is None
    assert live.observe(2, "blue") is None
    assert live.observe(3, "blue") is None
    assert live.choices == [((1,), ())]
    assert not live.market.withdrawable()
    live.accept = True
    action, _ = live.observe(4, "blue", "green")
    assert action.partner == 2
    assert live.choices[-1] == ((1, 2), ())


@pytest.mark.parametrize("version", ["v13", "v13.1"])
@pytest.mark.parametrize("counter", [False, True])
def test_price_seen_just_before_timeout_must_reach_buyer_before_idle_withdrawal(
    live, monkeypatch, version, counter
):
    live.market.policy.version = version
    revised = TradeOffer("row-2", 1, 0, ORE, WOOD)
    colors = () if counter else ("blue",)
    if counter:
        monkeypatch.setattr(
            live.market, "_counter_inputs", lambda *_: [(None, (3, 5), revised, None, None)]
        )
    assert live.observe(7.99, *colors) is None
    live.now = 8.01
    assert not live.market.withdrawable()
    action, _ = live.observe(8.1, *colors)
    assert action.kind == (TAKE_COUNTER if counter else "FINALIZE_TRADE")
    assert action.partner == 1
    assert len(live.choices) == 1
    assert not live.market.withdrawable()


def test_pass_or_disappearing_partner_allows_expiration(live):
    live.accept = False
    assert live.observe(7.99, "blue") is None
    assert live.observe(8.0, "blue") is None
    assert len(live.choices) == 1
    assert live.market.withdrawable()


def test_withdrawn_willingness_is_not_an_offer(live):
    assert live.observe(7.99, "blue") is None
    assert live.observe(8.0) is None
    assert not live.choices
    assert live.market.withdrawable()


def test_v13_waits_full_window_even_after_a_partner_is_willing(live):
    live.market.policy.version = "v13"
    assert live.observe(2, "blue") is None
    assert live.observe(7.9, "blue") is None
    assert not live.choices
    action, _ = live.observe(8, "blue")
    assert action.partner == 1
