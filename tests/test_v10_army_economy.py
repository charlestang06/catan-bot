from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import ZERO, Action, Building, DecisionContext, Observation, PublicPlayer
from colonist_rl.planner.v10_army_economy import _card_value, choose_army_economy


def position(hand, actions, dev=ZERO, remaining=16, rolled=True):
    board = BoardSpec.from_hexes([(0, 0), (1, 0), (0, 1)], ["WHEAT", "ORE", "DESERT"], [6, 8, 0])
    site = min(set(board.tile_vertices[0]).intersection(board.tile_vertices[1]))
    players = tuple(
        PublicPlayer(i, 2, sum(hand) if i == 0 else 3, sum(dev) if i == 0 else 0) for i in range(4)
    )
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 90, 18, rolled),
        players,
        hand,
        dev,
        (Building(site, 0),),
        (),
        2,
        actions,
        bank=(15, 12, 12, 12, 12),
        development_cards_remaining=remaining,
    )


def test_first_city_is_an_investment_even_when_a_card_is_affordable():
    buy = Action("BUY_DEVELOPMENT_CARD")
    view = position((0, 0, 1, 2, 3), (buy,))
    city = Action("BUILD_CITY", target=view.buildings[0].vertex)
    view = replace(view, legal_actions=(buy, city))
    assert choose_army_economy(view, buy) is city


def test_funds_card_through_two_legal_exchanges_and_respects_public_stock():
    wait = Action("END_TURN")
    wheat = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 1, 0))
    ore = Action("MARITIME_TRADE", give=(0, 4, 0, 0, 0), receive=(0, 0, 0, 0, 1))
    start = position((4, 4, 1, 0, 0), (wait, wheat, ore))
    assert choose_army_economy(start, wait) is wheat
    after = replace(start, hand=(0, 4, 1, 1, 0), legal_actions=(wait, ore))
    assert choose_army_economy(after, wait) is ore
    card = Action("BUY_DEVELOPMENT_CARD")
    funded = replace(after, hand=(0, 0, 1, 1, 1), legal_actions=(wait, card))
    assert choose_army_economy(funded, wait) is card
    assert choose_army_economy(replace(start, development_cards_remaining=0), wait) is wait
    assert choose_army_economy(replace(start, bank=(0, 0, 0, 0, 0)), wait) is wait


def test_approaching_army_makes_knights_more_valuable_than_the_first_knight():
    view = position((0, 0, 1, 1, 1), (Action("BUY_DEVELOPMENT_CARD"),))
    player, *rivals = view.players
    assert _card_value(view, player, rivals) < _card_value(
        view, replace(player, played_knights=2), rivals
    )
    assert _card_value(view, replace(player, has_largest_army=True), rivals) < _card_value(
        view, player, rivals
    )


def test_playing_a_knight_frees_the_next_turns_card_slot_without_creating_seven_exposure():
    roll = Action("ROLL")
    knight = Action("PLAY_KNIGHT_CARD")
    view = position((0, 0, 1, 1, 1), (roll, knight), dev=(1, 0, 0, 0, 0), rolled=False)
    assert choose_army_economy(view, roll) is knight
    assert choose_army_economy(replace(view, hand=(0, 0, 1, 3, 3)), roll) is roll
    assert (
        choose_army_economy(
            replace(view, legal_actions=(roll, knight, Action("PLAY_MONOPOLY", resource="ORE"))),
            roll,
        )
        is roll
    )
