from dataclasses import replace

import pytest

from colonist_rl.e2e_game import EndToEndGame, legal_offers
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.trades import validate_trade_offer


def first_offer(game):
    policy = HeuristicPolicy(seed=11)
    while not game.done:
        view, offers = game.decision()
        if offers:
            return view, offers
        game.step(view.legal_actions.index(policy.act(view)))
    raise AssertionError("never reached an offer opportunity")


def test_all_native_actions_and_full_affordable_directed_offer_menu():
    game = EndToEndGame(9)
    initial, offers = game.decision()
    assert len(initial.legal_actions) == 54 and not offers
    with pytest.raises(ValueError, match="index"):
        game.step(-1)
    view, offered = first_offer(game)
    assert all(validate_trade_offer(o, view, view.context) for o in offered)
    assert all(o.proposer == view.player_id for o in offered)
    assert {o.recipient for o in offered} == set(view.context.eligible_partners)
    rich = replace(view, hand=(2,) * 5)
    menu = legal_offers(rich)
    assert len(menu) == len(set(menu)) == 210
    assert {sum(o.give) for o in menu} == {1, 2} and {sum(o.receive) for o in menu} == {1}
    # Recipient private information and estimated hands cannot gate a bid.
    missing = replace(rich, players=(), beliefs=())
    assert legal_offers(missing) == menu
    assert not legal_offers(replace(rich, context=replace(rich.context, free_roads=1)))
    assert not legal_offers(replace(rich, context=replace(rich.context, has_rolled=False)))
    assert not legal_offers(replace(rich, legal_actions=()))


@pytest.mark.parametrize("response", ["ACCEPT_TRADE", "REJECT_TRADE"])
def test_directed_trade_is_one_decision_per_seat_and_at_most_one_bid_per_turn(response):
    game = EndToEndGame(19)
    view, offers = first_offer(game)
    for i, offer in enumerate(offers):
        # Test fixture checks that the selected recipient can actually accept.
        partner_hand = game._env.observe(offer.recipient).hand
        if all(p >= n for p, n in zip(partner_hand, offer.receive, strict=True)):
            break
    else:
        raise AssertionError("no affordable offer in test fixture")
    proposer_hand = view.hand
    game.step(len(view.legal_actions) + i)
    incoming, offers = game.decision()
    assert incoming.player_id == offer.recipient
    assert incoming.context.offer == offer
    assert not offers
    assert {a.kind for a in incoming.legal_actions} == {"ACCEPT_TRADE", "REJECT_TRADE"}
    game.step(next(i for i, a in enumerate(incoming.legal_actions) if a.kind == response))
    resumed, offers = game.decision()
    assert resumed.player_id == view.player_id and resumed.context.kind == "PLAY_TURN"
    assert not offers
    assert game.steps == view.context.version + 2
    assert game.offer_count == 1 and game.accept_count == int(response == "ACCEPT_TRADE")
    delta = tuple(r - g for g, r in zip(offer.give, offer.receive, strict=True))
    assert resumed.hand == tuple(
        n + (d if response == "ACCEPT_TRADE" else 0)
        for n, d in zip(proposer_hand, delta, strict=True)
    )
    assert game._env.observe(offer.recipient).hand == tuple(
        n - (d if response == "ACCEPT_TRADE" else 0)
        for n, d in zip(partner_hand, delta, strict=True)
    )


def test_stock_keeps_its_directed_terms_and_out_of_menu_bids_fail_loudly():
    game = EndToEndGame(9)
    view, offers = first_offer(game)
    selected = next(o for o in offers if sum(o.give) == 2)

    class Stock:
        def propose(self, observed):
            assert observed == view
            return self.bid

        def act(self, observed):
            return next(a for a in observed.legal_actions if a.kind == "END_TURN")

    stock = Stock()
    stock.bid = replace(selected, offer_id="stock-specific-id")
    assert game.stock_index(stock) == len(view.legal_actions) + offers.index(selected)
    stock.bid = replace(selected, receive=tuple(2 * n for n in selected.receive))
    with pytest.raises(ValueError, match="stock proposal"):
        game.stock_index(stock)
    stock.bid = None
    assert view.legal_actions[game.stock_index(stock)].kind == "END_TURN"
    stock.bid = replace(selected, offer_id="stock-specific-id")
    index = game.stock_index(stock)
    assert game.decision()[1] == offers
    game.step(index)
    response, _ = game.decision()
    assert response.context.offer == stock.bid
    assert {a.offer_id for a in response.legal_actions} == {"stock-specific-id"}


def test_common_dice_after_an_extra_rejected_offer_and_hard_cap():
    def play(trading):
        policy = HeuristicPolicy(seed=7)
        game = EndToEndGame(9, chance_seed=34, trading=trading, max_steps=100)
        while not game.done:
            view, offers = game.decision()
            if offers and not game.offer_count:
                index = len(view.legal_actions)
            elif view.context.offer:
                index = next(
                    i for i, a in enumerate(view.legal_actions) if a.kind == "REJECT_TRADE"
                )
            else:
                index = view.legal_actions.index(policy.act(view))
            game.step(index)
        assert game.steps == 100 and game.truncated and game.winner is None
        assert len(game.points) == 4
        with pytest.raises(ValueError, match="ended"):
            game.decision()
        return game

    with_trade, no_trade = play(True), play(False)
    assert with_trade.offer_count == 1 and no_trade.offer_count == 0
    length = min(len(with_trade.rolls), len(no_trade.rolls))
    assert length > 5
    assert with_trade.rolls[:length] == no_trade.rolls[:length]
