from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import ZERO, Action, Building, DecisionContext, Observation, PublicPlayer
from colonist_rl.planner.v10_tempo_spend import choose_spend


def position(hand, options, resources=("ORE", "ORE")):
    board = BoardSpec.from_hexes([(0, 0), (1, 0), (0, 1)], [*resources, "DESERT"], [6, 8, 0])
    site = min(set(board.tile_vertices[0]).intersection(board.tile_vertices[1]))
    players = tuple(PublicPlayer(i, 2, sum(hand) if i == 0 else 4, 0) for i in range(4))
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 80, 18, True),
        players,
        hand,
        ZERO,
        (Building(site, 0),),
        (),
        2,
        options,
    )


def test_one_exchange_can_upgrade_a_productive_opening_now():
    card, wait = Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")
    trade = Action("MARITIME_TRADE", give=(4, 0, 0, 0, 0), receive=(0, 0, 0, 1, 0))
    view = position((4, 0, 1, 1, 3), (wait, card, trade))
    assert choose_spend(view, card) is trade
    assert choose_spend(replace(view, legal_actions=(wait, card)), card) is wait


def test_short_save_depends_on_joint_production_and_preserves_development_races():
    card, wait = Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")
    view = position((0, 0, 1, 2, 2), (wait, card))
    assert choose_spend(view, card) is wait
    assert choose_spend(position(view.hand, view.legal_actions, ("BRICK", "WOOD")), card) is card
    players = (replace(view.players[0], played_knights=2), *view.players[1:])
    assert choose_spend(replace(view, players=players), card) is card
    players = (view.players[0], replace(view.players[1], victory_points=8), *view.players[2:])
    assert choose_spend(replace(view, players=players), card) is card


def test_spending_overlay_delivers_the_legal_city_and_leaves_other_phases_alone():
    card = Action("BUY_DEVELOPMENT_CARD")
    view = position((0, 0, 1, 2, 3), (card,))
    city = Action("BUILD_CITY", target=view.buildings[0].vertex)
    view = replace(view, legal_actions=(card, city))
    assert choose_spend(view, card) is city
    assert (
        choose_spend(replace(view, context=replace(view.context, has_rolled=False)), card) is card
    )
