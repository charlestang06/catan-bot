from dataclasses import replace

import numpy as np
from test_dynamic_trade_policy import city_position
from test_v10_adaptive_market import Stock, position

from colonist_rl.contracts import Building, TradeOffer
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory, TurnLedger
from colonist_rl.trades import validate_trade_offer
from colonist_rl.v10_fast_market import FastAdaptiveMarket
from colonist_rl.v10_rebid_market import RebidMarket, _reverses_trades

_HANDS = ((0, 0, 1, 0, 1), (0, 3, 3, 2, 2), (3, 3, 0, 2, 2), (3, 1, 0, 1, 2))


def sale_view(hands, version):
    v = city_position(hands)
    return replace(
        v,
        buildings=(Building(2, 0), Building(11, 1), Building(33, 2)),
        context=replace(v.context, version=version),
    )


def book_sale(ledger, view, request, hands):
    seller = request.audience[0]
    offer = TradeOffer(
        str(view.context.version), view.player_id, seller, request.give, request.receive
    )
    assert validate_trade_offer(offer, view, view.context)
    assert (np.array(hands[seller]) >= request.receive).all()
    token = ledger.submitted(view, request)
    assert ledger.settle(token, offer)
    net = np.asarray(request.receive) - request.give
    hands[0] = tuple(map(int, np.array(hands[0]) + net))
    hands[seller] = tuple(map(int, np.array(hands[seller]) - net))
    return sale_view(hands, view.context.version + 1), offer


def test_a_second_completed_premium_sale_is_legal_on_the_fresh_hand():
    hands = list(_HANDS)
    v = sale_view(hands, 12)
    rebid = RebidMarket(Stock())
    ref = FastAdaptiveMarket(Stock())
    ledger = TurnLedger(3)
    first = rebid.propose_quote(v, ledger.history_for(v))
    assert first == ref.propose_quote(v, ledger.history_for(v))
    assert first == QuoteRequest((3,), (0, 0, 1, 0, 0), (1, 0, 0, 0, 1))
    next_view, first_sale = book_sale(ledger, v, first, hands)
    history = ledger.history_for(next_view)
    assert history.remaining == 2 and history.settled == (first_sale,)
    second = rebid.propose_quote(next_view, history)
    assert second != ref.propose_quote(next_view, history)
    assert second == QuoteRequest((1,), (1, 0, 0, 0, 0), (0, 0, 0, 1, 1))
    assert not _reverses_trades(second, history)
    third_view, second_sale = book_sale(ledger, next_view, second, hands)
    latest = ledger.history_for(third_view)
    assert latest.remaining == 1 and latest.settled == (first_sale, second_sale)
    assert third_view.hand == (0, 0, 0, 1, 3)
    rebid.propose_quote(third_view, latest)
    assert rebid.research_changes["consents_observed"] == 2
    assert rebid.research_changes["followup_premium_after_sale"] >= 1


def test_stale_hand_preexisting_receipt_wrong_recipient_and_refusals_do_not_unlock_rebid():
    v = sale_view(list(_HANDS), 12)
    p = RebidMarket(Stock())
    first = p.propose_quote(v, TurnHistory(3))
    pending = p._pending_premium
    sale = TradeOffer("actual", 0, 3, first.give, first.receive)
    fresh = replace(v, hand=pending.hand_after_sale, context=replace(v.context, version=13))
    assert pending.settled_on(fresh, TurnHistory(2, settled=(sale,)))
    assert not pending.settled_on(v, TurnHistory(2, settled=(sale,)))
    assert not replace(pending, earlier_deals=frozenset({"actual"})).settled_on(
        fresh, TurnHistory(2, settled=(sale,))
    )
    assert not pending.settled_on(fresh, TurnHistory(2, settled=(replace(sale, recipient=1),)))
    assert not pending.settled_on(fresh, TurnHistory(2, settled=(replace(sale, proposer=2),)))
    h = TurnHistory(2, declined=frozenset((s, first.give, first.receive) for s in first.audience))
    ref = FastAdaptiveMarket(Stock())
    ref.propose_quote(v, TurnHistory(3))
    assert p.propose_quote(v, h) == ref.propose_quote(v, h)
    assert p.research_changes["followup_premium_after_sale"] == 0


def test_last_slot_preserves_any_direct_quote_and_never_repeats_a_refused_price():
    v = position()
    h = TurnHistory(1)
    p = RebidMarket(Stock())
    given = FastAdaptiveMarket(Stock()).propose_quote(v, h)
    assert given and p.propose_quote(v, h) == given
    v = sale_view(list(_HANDS), 12)
    assert FastAdaptiveMarket(Stock()).propose_quote(v, h) is None
    surplus = RebidMarket(Stock()).propose_quote(v, h)
    assert surplus
    refused = frozenset((s, surplus.give, surplus.receive) for s in surplus.audience)
    other = RebidMarket(Stock()).propose_quote(
        v, TurnHistory(1, declined=refused, attempted=refused)
    )
    if other is not None:
        assert all((s, other.give, other.receive) not in refused for s in other.audience)
    assert RebidMarket(Stock()).propose_quote(v, TurnHistory(0)) is None
    assert RebidMarket(Stock(True)).propose_quote(v, TurnHistory(1)) is None


def test_a_third_price_cannot_close_a_three_trade_cycle():
    wood, brick, ore = (1, 0, 0, 0, 0), (0, 1, 0, 0, 0), (0, 0, 0, 0, 1)
    old = TradeOffer("a", 0, 1, wood, brick)
    last = TradeOffer("b", 0, 2, brick, ore)
    assert _reverses_trades(QuoteRequest((3,), ore, wood), TurnHistory(1, settled=(old, last)))
    assert not _reverses_trades(
        QuoteRequest((3,), ore, (1, 1, 0, 0, 0)), TurnHistory(1, settled=(old, last))
    )
