from dataclasses import replace

from test_dynamic_trade_policy import EMPTY, ORE, TWO_ORE, WOOD, city_position

from colonist_rl.contracts import Building, HandPosterior, ResourceBelief
from colonist_rl.dynamic_market import QuoteRequest, TurnHistory
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.dynamic_trade_policy import DynamicTradePolicy
from colonist_rl.planner.v9_presets import HAND_FORECAST_PRESETS

TWO_BRICK = (0, 2, 0, 0, 0)
TWO_WOOD = (2, 0, 0, 0, 0)


def offer_view(buyer, a, b):
    view = city_position((buyer, a, b, EMPTY))
    count = sum(a)
    return replace(
        view,
        buildings=(Building(2, 0), Building(11, 1), Building(45, 2)),
        beliefs=tuple(
            ResourceBelief(seat.player_id, (count / 5,) * 5, EMPTY, (count,) * 5,
                           (0.25,) * 5)
            if seat.player_id in (1, 2) else seat
            for seat in view.beliefs
        ),
    )


def with_hands(view, states, weights):
    return replace(view, hand_posterior=HandPosterior((0, 1, 2, 3), states, weights))


def test_premium_price_uses_named_seller_probabilities_and_follows_refusals():
    view = offer_view(TWO_ORE, TWO_BRICK, TWO_WOOD)
    worlds = ((view.hand, TWO_BRICK, TWO_WOOD, EMPTY), (view.hand, TWO_WOOD, TWO_BRICK, EMPTY))
    policy = dynamic_v9_player("v10-ladder-forecast")
    for weights, supplier in [((1., 0.), 1), ((0., 1.), 2)]:
        public = with_hands(view, worlds, weights)
        first = policy.propose_quote(public, TurnHistory(3))
        assert first == QuoteRequest((supplier,), ORE, TWO_BRICK)
        refused = frozenset({(supplier, ORE, TWO_BRICK)})
        later = policy.propose_quote(public, TurnHistory(2, declined=refused))
        assert later is None or (supplier not in later.audience or
                                 (later.give, later.receive) != (ORE, TWO_BRICK))


def test_direct_final_offer_uses_forecast_supplier_and_plain_ladder_ignores_posterior():
    view = offer_view((2, 0, 0, 2, 2), ORE, WOOD)
    worlds = ((view.hand, ORE, WOOD, EMPTY), (view.hand, WOOD, ORE, EMPTY))
    plain = dynamic_v9_player("v10-ladder")
    combined = dynamic_v9_player("v10-ladder-forecast")
    assert "v10-ladder-forecast" in HAND_FORECAST_PRESETS
    assert "v10-ladder" not in HAND_FORECAST_PRESETS
    history = TurnHistory(1)
    original = plain.propose_quote(view, history)
    assert combined.propose_quote(view, history) == original
    for weights, supplier in [((0.99, 0.01), 1), ((0.01, 0.99), 2)]:
        public = with_hands(view, worlds, weights)
        direct = combined.propose_quote(public, history)
        assert direct == DynamicTradePolicy.propose_quote(combined, public, history)
        assert direct == QuoteRequest((supplier,), TWO_WOOD, ORE)
        assert plain.propose_quote(public, history) == original


def test_premium_quotes_depend_only_on_each_sellers_marginal():
    view = offer_view(TWO_ORE, TWO_BRICK, TWO_WOOD)
    worlds_a = ((view.hand, TWO_BRICK, TWO_BRICK, EMPTY), (view.hand, TWO_WOOD, TWO_WOOD, EMPTY))
    worlds_b = ((view.hand, TWO_BRICK, TWO_BRICK, EMPTY),
                (view.hand, TWO_WOOD, TWO_BRICK, EMPTY),
                (view.hand, TWO_BRICK, TWO_WOOD, EMPTY))
    policy = dynamic_v9_player("v10-ladder-forecast")
    bids = [
        policy.propose_quote(with_hands(view, worlds, weights), TurnHistory(3))
        for worlds, weights in [(worlds_a, (0.95, 0.05)), (worlds_b, (0.90, 0.05, 0.05))]
    ]
    assert bids[0] == QuoteRequest((1, 2), ORE, TWO_BRICK)
    assert bids[0] == bids[1]


def test_premium_vetoes_only_positive_mass_that_can_fund_the_sellers_winning_city():
    safe_hand = (0, 2, 4, 0, 0)
    city_short_one_ore = (0, 2, 0, 2, 2)
    view = offer_view(TWO_ORE, safe_hand, safe_hand)
    view = replace(
        view,
        context=replace(view.context, eligible_partners=(1,)),
        players=tuple(
            replace(player, victory_points=9) if player.player_id == 1 else player
            for player in view.players
        ),
    )
    worlds = ((view.hand, safe_hand, safe_hand, EMPTY),
              (view.hand, city_short_one_ore, safe_hand, EMPTY))
    policy = dynamic_v9_player("v10-ladder-forecast")
    history = TurnHistory(3)
    offer = QuoteRequest((1,), ORE, TWO_BRICK)

    assert policy.propose_quote(with_hands(view, worlds[:1], (1.,)), history) == offer
    assert policy.propose_quote(with_hands(view, worlds, (1., 0.)), history) == offer
    assert policy.propose_quote(with_hands(view, worlds, (.999999, .000001)), history) is None


def test_unpayable_seller_hands_count_towards_premium_fill_odds():
    view = offer_view(TWO_ORE, TWO_BRICK, TWO_WOOD)
    view = replace(view, context=replace(view.context, eligible_partners=(1,)))
    worlds = ((view.hand, TWO_BRICK, TWO_WOOD, EMPTY),
              (view.hand, TWO_WOOD, TWO_BRICK, EMPTY))
    policy = dynamic_v9_player("v10-ladder-forecast")
    # A seller who holds two wood has already declined the other payable basket.
    history = TurnHistory(2, declined=frozenset({(1, ORE, TWO_WOOD)}))
    offer = QuoteRequest((1,), ORE, TWO_BRICK)
    assert policy.propose_quote(with_hands(view, worlds, (1., 0.)), history) == offer
    assert policy.propose_quote(with_hands(view, worlds, (.000001, .999999)), history) is None
