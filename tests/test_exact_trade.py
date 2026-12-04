from dataclasses import replace

import pytest

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
    TradeOffer,
)
from colonist_rl.planner.exact_trade import eligible_trade_partners, meets_trade_requirements

WOOD = (1, 0, 0, 0, 0)
BRICK = (0, 1, 0, 0, 0)
SHEEP = (0, 0, 1, 0, 0)
WHEAT = (0, 0, 0, 1, 0)
ORE = (0, 0, 0, 0, 1)


def trade(hand, pay, get, *, incoming=True, partner_vp=4):
    if incoming:
        offer = TradeOffer("test", 1, 0, get, pay)
        context = DecisionContext("TRADE_RESPONSE", 0, 1, 3, has_rolled=True, offer=offer)
        menu = tuple(Action(kind, offer_id="test") for kind in ("ACCEPT_TRADE", "REJECT_TRADE"))
    else:
        offer = TradeOffer("test", 0, 1, pay, get)
        context = DecisionContext("PLAY_TURN", 0, 0, 3, has_rolled=True, eligible_partners=(2, 1))
        menu = (Action("END_TURN"),)
    view = Observation(
        0,
        BoardSpec.standard(seed=7),
        RulesConfig.standard(),
        context,
        (
            PublicPlayer(0, 4, sum(hand), 2),
            PublicPlayer(1, partner_vp, 4, 0),
            PublicPlayer(2, 9, 2, 0),
        ),
        hand,
        (0, 0, 0, 0, 2),
        (Building(0, 0),),
        (),
        0,
        menu,
    )
    return view, offer


@pytest.mark.parametrize("incoming", [False, True], ids=["proposal", "response"])
@pytest.mark.parametrize("partner_vp,allowed", [(3, True), (4, True), (5, False)])
def test_compare_public_scores_in_both_directions(incoming, partner_vp, allowed):
    # Two hidden points would put us ahead of a five-point partner privately.
    view, offer = trade((1, 0, 0, 2, 2), WOOD, ORE, incoming=incoming, partner_vp=partner_vp)
    assert meets_trade_requirements(view, offer) is allowed
    if not incoming:
        assert eligible_trade_partners(view) == ((1,) if allowed else ())


@pytest.mark.parametrize(
    "hand,pay,get,allowed",
    [
        ((2, 0, 0, 1, 2), (2, 0, 0, 0, 0), (0, 0, 0, 1, 1), True),
        ((2, 0, 0, 1, 2), WOOD, WHEAT, False),  # Still short ore.
        ((1, 0, 0, 2, 2), WOOD, (0, 0, 0, 0, 2), False),  # One extra ore.
        ((1, 0, 0, 2, 2), WOOD, (0, 1, 0, 0, 1), False),  # An unrelated brick.
        ((1, 0, 0, 2, 2), WHEAT, ORE, False),  # Spends wheat reserved for the city.
        ((1, 0, 0, 2, 3), WOOD, ORE, False),  # Could buy the city already.
        ((1, 0, 1, 2, 2), WOOD, ORE, True),  # An affordable card still leaves the city short.
    ],
)
def test_receive_the_whole_deficit_and_pay_from_surplus(hand, pay, get, allowed):
    view, offer = trade(hand, pay, get)
    assert meets_trade_requirements(view, offer) is allowed


@pytest.mark.parametrize(
    "piece_count,hand,pay,get",
    [
        ("roads_left", (1, 0, 0, 0, 1), ORE, BRICK),
        ("settlements_left", (1, 1, 1, 0, 1), ORE, WHEAT),
        ("cities_left", (1, 0, 0, 2, 2), WOOD, ORE),
    ],
)
def test_purchase_requires_a_remaining_piece_and_legal_location(piece_count, hand, pay, get):
    view, offer = trade(hand, pay, get)
    if piece_count == "settlements_left":
        view = replace(view, buildings=(), roads=(Road(0, 0),))
    assert meets_trade_requirements(view, offer)
    own, *rivals = view.players
    exhausted = replace(view, players=(replace(own, **{piece_count: 0}), *rivals))
    assert not meets_trade_requirements(exhausted, offer)
    if piece_count == "settlements_left":
        # The enemy occupies one end of our only road, excluding both ends.
        blocked = replace(view, buildings=(Building(view.board.edges[0][0], 1),))
    elif piece_count == "cities_left":
        blocked = replace(view, buildings=(Building(0, 0, level=2),))
    else:
        blocked = replace(view, buildings=(), roads=())
    assert not meets_trade_requirements(blocked, offer)


def test_buying_a_development_card_requires_publicly_available_deck_stock():
    view, offer = trade((1, 0, 0, 1, 1), WOOD, SHEEP)
    assert meets_trade_requirements(view, offer)
    own, rival, other = view.players
    # All knights played, five points held, and the six action cards may have been played.
    exhausted = replace(
        view, players=(own, replace(rival, played_knights=14, development_count=3), other)
    )
    assert not meets_trade_requirements(exhausted, offer)
