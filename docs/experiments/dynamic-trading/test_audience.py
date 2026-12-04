"""Real, unmodified simulator positions from board seed 0, with scripted replies."""

from copy import deepcopy
from dataclasses import replace

import pytest
from audience import Market

from colonist_rl.contracts import Action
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
        action = next(
            (a for a in view.legal_actions if a.kind in ("ROLL", "END_TURN")),
            view.legal_actions[0],
        )
        view = game.step(action).observation
    assert view.player_id == 0 and view.hand == (1, 0, 2, 0, 0)
    return game


def answer(quote, kind="ACCEPT_TRADE"):
    return Action(kind, offer_id=quote.quote_id)


def hands(game):
    # Referee-only assertions. A responder gets only market.response_view(...).
    return tuple(game.observe(s).hand for s in range(4))


@pytest.mark.parametrize("profile", ("first_accept", "proposer_selects"))
def test_shop_for_wheat_then_ore_and_buy_a_card_in_one_turn(game, profile):
    market = Market(game, profile)
    start_turn = game.observe().context.turn_number
    card = Action("BUY_DEVELOPMENT_CARD")
    assert card not in game.observe().legal_actions

    first = market.post(0, game.version, (1, 3), WOOD, WHEAT)
    market.respond(first, 3, answer(first, "REJECT_TRADE"))
    market.respond(first, 1, answer(first))
    if profile == "proposer_selects":
        market.select(first, 0, 1)
    assert game.observe().hand == (0, 0, 2, 1, 0)
    assert card not in game.observe().legal_actions

    second = market.post(0, game.version, (1, 2, 3), SHEEP, ORE)
    before = hands(game)
    for seat in second.audience:
        view = market.response_view(second, seat)
        # Compare all seat-private cards, beliefs, board, legal actions, and public
        # history against an actual native one-recipient invitation on a fork.
        native = deepcopy(game).offer_trade(second.for_seat(seat))
        assert native.context.version == view.context.version + 1
        assert view == replace(native, context=replace(native.context, version=second.version))
    assert answer(second) not in market.response_view(second, 1).legal_actions
    if profile == "proposer_selects":
        market.respond(second, 3, answer(second))
        market.respond(second, 2, answer(second))
        assert market.willing(second) == (2, 3)
        assert hands(game) == before and game.version == second.version
        market.select(second, 0, 2)
    else:
        market.respond(second, 2, answer(second))
    with pytest.raises(ValueError, match="no longer open"):
        market.respond(second, 3, answer(second))
    after = hands(game)
    assert after == ((0, 0, 1, 1, 1), before[1], (0, 1, 2, 0, 0), before[3])
    assert [e.seat for e in market.history if e.kind == "settled"] == [1, 2]
    assert card in game.observe().legal_actions
    view = game.step(card).observation
    assert view.context.turn_number == start_turn and sum(view.development) == 1
    game.assert_resource_conservation()


def test_singleton_retry_ids_and_stale_decisions(game):
    market = Market(game, "first_accept")
    version = game.version
    old = market.post(0, version, (1,), WOOD, WHEAT)
    with pytest.raises(ValueError, match="outside the audience"):
        market.response_view(old, 2)
    market.respond(old, 1, answer(old, "REJECT_TRADE"))
    fresh = market.post(0, version, (1,), WOOD, WHEAT)
    assert fresh.quote_id != old.quote_id
    with pytest.raises(ValueError, match="illegal response"):
        market.respond(fresh, 1, answer(old))
    result = market.respond(fresh, 1, answer(fresh))
    assert result.observation.hand == (0, 0, 2, 1, 0)
    with pytest.raises(ValueError, match="current spending"):
        market.post(0, version, (1,), SHEEP, BRICK)
    assert [e.kind for e in market.history] == [
        "posted",
        "declined",
        "no_partner",
        "posted",
        "willing",
        "settled",
    ]


def test_withdrawal_cancellation_and_silence_transfer_nothing(game):
    before = hands(game)
    market = Market(game, "proposer_selects")
    quote = market.post(0, game.version, (1, 2, 3), WOOD, BRICK)
    market.respond(quote, 2, answer(quote))
    market.withdraw(quote, 2)
    with pytest.raises(ValueError, match="willing partner"):
        market.select(quote, 0, 2)
    market.expire(quote)
    assert [e.kind for e in market.history] == ["posted", "willing", "withdrawn", "expired"]
    with pytest.raises(ValueError, match="no longer open"):
        market.respond(quote, 3, answer(quote))
    new = market.post(0, game.version, (1, 2), WOOD, BRICK)
    market.respond(new, 1, answer(new))
    market.withdraw(new, 0)
    with pytest.raises(ValueError, match="no longer open"):
        market.select(new, 0, 1)
    assert hands(game) == before
    obsolete = market.post(0, game.version, (1,), WOOD, BRICK)
    game.step(Action("END_TURN"))
    with pytest.raises(ValueError, match="no longer open"):
        market.respond(obsolete, 1, answer(obsolete))
    assert market.history[-1].kind == "expired"


def test_two_for_two_bundle_checks_each_invited_seats_hand(game):
    market = Market(game, "proposer_selects")
    give, receive = (1, 0, 1, 0, 0), (0, 0, 0, 1, 1)
    quote = market.post(0, game.version, (1, 2, 3), give, receive)
    for seat in (1, 2):
        with pytest.raises(ValueError, match="illegal response"):
            market.respond(quote, seat, answer(quote))
    market.respond(quote, 3, answer(quote))
    result = market.select(quote, 0, 3)
    assert result.observation.hand == (0, 0, 1, 1, 1)
    assert game.observe(3).hand == (1, 1, 1, 0, 0)
    game.assert_resource_conservation()
