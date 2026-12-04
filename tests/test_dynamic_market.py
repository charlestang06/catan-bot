from copy import deepcopy
from dataclasses import replace
from itertools import permutations

import pytest

from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.dynamic_market import Market, QuoteRequest, TurnHistory, TurnLedger
from colonist_rl.simulator import corrected_game

WOOD = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
SHEEP = (0, 0, 1, 0, 0)
WHEAT = (0, 0, 0, 1, 0)
ORE = (0, 0, 0, 0, 1)


@pytest.fixture
def game():
    game = corrected_game(cache_observations=True)
    view = game.reset(seed=0)
    for _ in range(18):
        move = next(
            (a for a in view.legal_actions if a.kind in ("ROLL", "END_TURN")),
            view.legal_actions[0],
        )
        view = game.step(move).observation
    assert view.player_id == 0 and view.hand == (1, 0, 2, 0, 0)
    return game


def reply(quote, accept):
    return Action("ACCEPT_TRADE" if accept else "REJECT_TRADE", offer_id=quote.quote_id)


def test_v9_and_market_controls_keep_the_recorded_opening_and_card_timing(monkeypatch):
    from colonist_rl.dynamic_play import _player, dynamic_v9_player
    from colonist_rl.planner import PlannerPolicy, policy

    view = corrected_game().reset(917673003)
    holding_time = []
    choose_monopoly = policy.choose_monopoly

    def observe_card_timing(*args, **kwargs):
        holding_time.append(kwargs["holding_time"])
        return choose_monopoly(*args, **kwargs)

    monkeypatch.setattr(policy, "choose_monopoly", observe_card_timing)
    for player, target, timed in (
        (PlannerPolicy(), 12, False),
        (PlannerPolicy(funding=False), 12, False),
        (dynamic_v9_player(), 13, True),
        (_player("stock"), 13, True),
        (_player("strict"), 13, True),
        (_player("permissive"), 13, True),
    ):
        holding_time.clear()
        assert player.act(view) == Action("BUILD_SETTLEMENT", target=target)
        assert holding_time and all(enabled is timed for enabled in holding_time)


@pytest.mark.parametrize(
    ("profile", "recipients", "seller"),
    [("first_accept", [3], 3), ("proposer_selects", [3, 2], 2)],
)
def test_default_policy_delivers_real_response_decisions(game, profile, recipients, seller):
    from colonist_rl.dynamic_play import V9_IDENTITY, Negotiation, dynamic_v9_player

    player = dynamic_v9_player()
    assert V9_IDENTITY == f"{player.stock.identity}+{player.trade_identity}"
    market = Market(game, profile)
    negotiation = Negotiation(
        market, game.observe(), QuoteRequest((2, 3), SHEEP, ORE), player, seed=1
    )
    seen = []
    while not negotiation.done:
        view = negotiation.response_view
        seen.append(view.player_id)
        assert view.hand == game.observe(view.player_id).hand
        result = negotiation.respond(reply(negotiation.quote, True))
    assert seen == recipients and negotiation.paid == seller
    assert result.observation.hand == (1, 0, 1, 0, 1)
    assert len(market.history_for(game.observe()).settled) == 1
    with pytest.raises(ValueError, match="ended"):
        negotiation.respond(reply(negotiation.quote, True))


@pytest.mark.parametrize("profile", ("first_accept", "proposer_selects"))
def test_two_willing_sellers_one_settlement_then_another_trade_and_purchase(game, profile):
    market = Market(game, profile, max_offers=2)
    version, turn = game.version, game.observe().context.turn_number
    quote = market.post(0, version, (1, 3), WOOD, WHEAT)
    market.respond(quote, 3, reply(quote, False))
    market.respond(quote, 1, reply(quote, True))
    if profile == "proposer_selects":
        assert game.version == version
        market.select(quote, 0, 1)
    assert game.observe().hand == (0, 0, 2, 1, 0)
    version = game.version
    quote = market.post(0, version, (1, 2, 3), SHEEP, ORE)
    for seat in quote.audience:
        native = deepcopy(game).offer_trade(quote.for_seat(seat))
        assert market.response_view(quote, seat) == replace(
            native, context=replace(native.context, version=version)
        )
    exempt_hand = game.observe(3).hand
    if profile == "proposer_selects":
        market.respond(quote, 3, reply(quote, True))
        market.respond(quote, 2, reply(quote, True))
        assert market.willing(quote) == (2, 3)
        assert game.version == version
        assert game.observe(3).hand == exempt_hand
        with pytest.raises(ValueError):
            market.select(quote, 1, 2)
        market.select(quote, 0, 2)
    else:
        market.respond(quote, 2, reply(quote, True))
    with pytest.raises(ValueError, match="no longer open"):
        market.respond(quote, 3, reply(quote, True))
    assert game.observe(3).hand == exempt_hand
    history = market.history_for(game.observe())
    assert [offer.recipient for offer in history.settled] == [1, 2]
    assert history.remaining == 0
    assert [e.seat for e in market.history if e.kind == "settled"] == [1, 2]
    result = game.step(Action("BUY_DEVELOPMENT_CARD"))
    assert result.observation.context.turn_number == turn
    assert sum(result.observation.development) == 1
    game.assert_resource_conservation()


def test_explicit_rejection_depends_on_price_seat_and_material_position(game):
    market = Market(game, max_offers=4)
    first = market.post(0, game.version, (1,), WOOD, WHEAT)
    market.respond(first, 1, reply(first, False))
    declined = market.history_for(game.observe())
    sent = frozenset({(1, WOOD, WHEAT)})
    assert declined == TurnHistory(3, declined=sent, attempted=sent)
    with pytest.raises(ValueError, match="already declined"):
        market.post(0, game.version, (1, 2), WOOD, WHEAT)
    # A different price to the same recipient remains available.
    changed = market.post(0, game.version, (1,), WOOD, BRICK)
    market.withdraw(changed, 0)
    # Buying ore from a different player changes the trader's hand and its
    # purchasable pieces. The original seller can now reconsider the same offer.
    intervening = market.post(0, game.version, (2,), SHEEP, ORE)
    market.respond(intervening, 2, reply(intervening, True))
    market.select(intervening, 0, 2)
    live = market.history_for(game.observe())
    assert live.remaining == 1 and not live.declined and not live.attempted
    assert declined.declined  # A saved policy view is immutable.
    later = market.post(0, game.version, (1,), WOOD, WHEAT)
    assert later.quote_id != first.quote_id
    market.expire(later)
    with pytest.raises(ValueError, match="budget"):
        market.post(0, game.version, (1,), WOOD, WHEAT)
    view = game.step(Action("END_TURN")).observation
    assert market.history_for(view) == TurnHistory(4)


def test_cancel_expiry_withdrawal_and_late_replies_move_no_cards(game):
    market = Market(game)
    before = tuple(game.observe(p).hand for p in range(4))
    version = game.version
    first = market.post(0, version, (1, 2), WOOD, BRICK)
    market.respond(first, 2, reply(first, True))
    with pytest.raises(ValueError, match="already replied"):
        market.respond(first, 2, reply(first, True))
    market.withdraw(first, 2)
    with pytest.raises(ValueError, match="willing"):
        market.select(first, 0, 2)
    market.withdraw(first, 0)
    second = market.post(0, version, (1, 2), WOOD, BRICK)
    with pytest.raises(ValueError):
        market.respond(second, 1, reply(first, True))
    with pytest.raises(ValueError):
        market.response_view(second, 3)
    market.expire(second)
    history = market.history_for(game.observe())
    assert history.attempted == {(1, WOOD, BRICK), (2, WOOD, BRICK)}
    assert not history.declined
    third = market.post(0, version, (1,), WOOD, BRICK)
    assert tuple(game.observe(p).hand for p in range(4)) == before
    game.step(Action("END_TURN"))
    with pytest.raises(ValueError, match="no longer open"):
        market.respond(third, 1, reply(third, True))
    assert [e.kind for e in market.history if e.kind != "posted"] == [
        "willing",
        "withdrawn",
        "cancelled",
        "expired",
        "expired",
    ]


def test_bundle_affordability_checked_per_responder(game):
    market = Market(game)
    terms = QuoteRequest((1, 2, 3), (1, 0, 1, 0, 0), (0, 0, 0, 1, 1))
    quote = market.post(0, game.version, terms.audience, terms.give, terms.receive)
    for seat in (1, 2):
        with pytest.raises(ValueError, match="illegal response"):
            market.respond(quote, seat, reply(quote, True))
    market.respond(quote, 3, reply(quote, True))
    result = market.select(quote, 0, 3)
    assert result.observation.hand == (0, 0, 1, 1, 1)
    assert game.observe(3).hand == (1, 1, 1, 0, 0)
    game.assert_resource_conservation()


def test_invalid_invites_keep_budget_and_reset_invalidates_quotes(game):
    market = Market(game)
    for audience in ((), (1, 1), (0,), (4,), (True,)):
        with pytest.raises(ValueError):
            market.post(0, game.version, audience, WOOD, ORE)
    with pytest.raises(ValueError):
        market.post(0, game.version, (1,), BRICK, WOOD)  # No brick in this hand.
    with pytest.raises(ValueError):
        market.post(0, game.version, (1,), WOOD, WOOD)
    assert market.history_for(game.observe()) == TurnHistory(3)
    quote = market.post(0, game.version, (1,), WOOD, WHEAT)
    own = game.observe()
    with pytest.raises(ValueError, match="current turn"):
        market.history_for(replace(own, context=replace(own.context, turn_number=999)))
    assert market.history_for(own).remaining == 2
    game.reset(seed=0)
    with pytest.raises(ValueError, match="resetting"):
        market.respond(quote, 1, reply(quote, True))


def test_adapter_ledger_retains_quote_position_and_ignores_old_receipts(game):
    ledger = TurnLedger(max_offers=2)
    initial = game.observe()
    old = ledger.submitted(initial)
    game.offer_trade(TradeOffer("other", 0, 2, SHEEP, ORE))
    updated = game.step(Action("ACCEPT_TRADE", offer_id="other")).observation
    assert initial.hand != updated.hand
    assert ledger.decline(old, 1, WOOD, WHEAT)
    assert (1, WOOD, WHEAT) not in ledger.history_for(updated).declined
    assert not ledger.decline(old, 1, WOOD, WHEAT)
    paid = ledger.submitted(updated)
    deal = TradeOffer("current", 0, 2, WOOD, WHEAT)
    assert ledger.settle(paid, deal)
    assert not ledger.settle(paid, deal)
    assert not ledger.decline(paid, 1, WOOD, WHEAT)
    assert ledger.history_for(updated) == TurnHistory(0, settled=(deal,))
    next_turn = game.step(Action("END_TURN")).observation
    assert ledger.history_for(next_turn) == TurnHistory(2)
    assert not ledger.decline(old, 1, WOOD, WHEAT)
    with pytest.raises(ValueError, match="obsolete turn"):
        ledger.history_for(initial)


def test_turn_owner_selects_off_turn_counter_among_other_willing_sellers(game):
    from colonist_rl.dynamic_counteroffers import CounterMarket

    market = CounterMarket(game, max_offers=1)
    before = tuple(game.observe(s).hand for s in range(4))
    quote = market.post(0, game.version, (2, 3), SHEEP, ORE)
    # Seat 3 will supply ore for two cards. Seat 2 accepts the original price.
    other_price = market.counter(quote, 3, give=ORE, receive=(1, 0, 1, 0, 0))
    market.respond(quote, 2, reply(quote, True))
    assert market.counters(quote, 0) == (other_price,)
    assert market.willing(quote) == (2,)
    assert tuple(game.observe(s).hand for s in range(4)) == before
    with pytest.raises(ValueError, match="addressed to the active player"):
        market.accept_counter(quote, 2, other_price)
    result = market.accept_counter(quote, 0, other_price)
    assert result.observation.hand == (0, 0, 1, 0, 1)
    assert game.observe(2).hand == before[2]
    assert game.observe(3).hand == tuple(
        h - g + r for h, g, r in zip(before[3], other_price.give, other_price.receive, strict=True)
    )
    assert result.observation.player_id == result.observation.context.turn_owner == 0
    (settled,) = market.history_for(result.observation).settled
    assert (settled.proposer, settled.recipient, settled.give, settled.receive) == (
        0,
        3,
        other_price.receive,
        other_price.give,
    )
    assert market.history_for(result.observation).remaining == 0
    assert [e.kind for e in market.history] == [
        "posted",
        "countered",
        "willing",
        "counter_selected",
        "settled",
    ]
    with pytest.raises(ValueError, match="no longer open"):
        market.select(quote, 0, 2)
    game.assert_resource_conservation()


def test_first_accept_expires_outstanding_counter(game):
    from colonist_rl.dynamic_counteroffers import CounterMarket

    market = CounterMarket(game, profile="first_accept")
    quote = market.post(0, game.version, (2, 3), SHEEP, ORE)
    rival_counter = market.counter(quote, 3, ORE, WOOD)
    result = market.respond(quote, 2, reply(quote, True))
    assert result.observation.hand == (1, 0, 1, 0, 1)
    with pytest.raises(ValueError, match="no longer open"):
        market.accept_counter(quote, 0, rival_counter)
    assert len(market.history_for(result.observation).settled) == 1


def test_counter_rejection_withdrawal_and_unfundable_owner_leave_parent_consistent(game):
    from colonist_rl.dynamic_counteroffers import CounterMarket

    market = CounterMarket(game)
    before = tuple(game.observe(s).hand for s in range(4))
    quote = market.post(0, game.version, (2, 3), SHEEP, ORE)
    with pytest.raises(ValueError, match="different, fundable price"):
        market.counter(quote, 3, ORE, SHEEP)  # Identical to original terms.
    with pytest.raises(ValueError, match="outside the audience"):
        market.counter(quote, 1, ORE, WOOD)
    with pytest.raises(ValueError, match="different, fundable price"):
        market.counter(quote, 3, WOOD, WHEAT)  # Seller has no wood.
    first = market.counter(quote, 2, ORE, WOOD)
    second = market.counter(quote, 3, ORE, receive=(2, 0, 0, 0, 0))
    with pytest.raises(ValueError, match="cannot pay"):
        market.accept_counter(quote, 0, second)
    market.withdraw(quote, 2)
    with pytest.raises(ValueError, match="no longer available"):
        market.accept_counter(quote, 0, first)
    market.reject_counter(quote, 0, second)
    assert market.active is None and market.history[-1].kind == "no_partner"
    assert tuple(game.observe(s).hand for s in range(4)) == before


@pytest.mark.parametrize("arrival", tuple(permutations((1, 2, 3))))
def test_three_outstanding_counteroffers_pay_only_chosen_seller_in_every_arrival_order(
    game, arrival
):
    from colonist_rl.dynamic_counteroffers import CounterMarket

    market = CounterMarket(game, profile="first_accept")
    quote = market.post(0, game.version, (1, 2, 3), SHEEP, ORE)
    before = tuple(game.observe(s).hand for s in range(4))
    offers = {}
    for seat in arrival:
        offers[seat] = market.counter(quote, seat, WHEAT if seat == 1 else ORE, WOOD)
    assert market.counters(quote, 0) == tuple(offers[s] for s in quote.audience)
    assert market.willing(quote) == ()
    selected = arrival[-1]
    market.accept_counter(quote, 0, offers[selected])
    for seat, offer in offers.items():
        if seat != selected:
            assert game.observe(seat).hand == before[seat]
        with pytest.raises(ValueError, match="no longer open"):
            market.accept_counter(quote, 0, offer)
    (paid,) = market.history_for(game.observe()).settled
    assert paid.recipient == selected and paid.receive == offers[selected].give
    game.assert_resource_conservation()
