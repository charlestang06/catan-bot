from dataclasses import replace

import numpy as np

from colonist_rl.board import BoardSpec, Port
from colonist_rl.contracts import Building, Road
from colonist_rl.planner.v9_discard_search import _next_purchase, rerank_finalists
from colonist_rl.planner.v9_neural_value import NeuralEconomy, inventory_values
from colonist_rl.simulator import corrected_game


def discard_view():
    initial = corrected_game().reset(13)
    seat = initial.player_id
    board = BoardSpec.from_hexes([(0, 0), (3, 0)], ["ORE", "DESERT"], [6, 0])
    return replace(
        initial,
        board=board,
        robber_tile=0,
        buildings=(Building(board.tile_vertices[0][0], seat),),
        context=replace(initial.context, kind="DISCARD", has_rolled=True, discard_remaining=5),
        players=tuple(
            replace(p, victory_points=8, roads_left=0) if p.player_id == seat else p
            for p in initial.players
        ),
        # The private VP is visible to this seat. A city wins from this position.
        development=(0, 0, 0, 0, 1),
        development_cards_remaining=0,
        hand=(4, 0, 1, 2, 3),
        legal_actions=(),
    )


def test_preserves_winning_city_among_finalists_even_with_lower_static_rank():
    view = discard_view()
    finalists = np.array([[0, 0, 1, 1, 3], [0, 0, 0, 2, 3]])
    # Force the static preference to distinguish the tactical priority from numerical logit gain.
    scores = np.array([100.0, 0.0])
    assert rerank_finalists(view, finalists, scores) == 1
    players = tuple(replace(p, cities_left=0) for p in view.players)
    assert rerank_finalists(replace(view, players=players), finalists, scores) == 0


def test_can_fund_a_winning_city_through_owned_port_only_if_bank_can_pay():
    view = discard_view()
    port = Port(tuple(view.board.tile_vertices[0][:2]), "WOOD", 2)
    view = replace(
        view, board=replace(view.board, ports=(port,)), hand=(4, 2, 2, 2, 2), bank=(0,) * 5
    )
    finalists = np.array([[0, 2, 1, 1, 2], [2, 0, 0, 2, 2]])
    scores = np.array([100.0, 0.0])
    assert rerank_finalists(view, finalists, scores) == 0
    assert rerank_finalists(replace(view, bank=(0, 0, 0, 0, 1)), finalists, scores) == 1


def test_unknown_bank_cannot_displace_a_guaranteed_settlement_win():
    view = discard_view()
    seat, board = view.player_id, view.board
    port = Port(tuple(board.tile_vertices[0][:2]), "WOOD", 2)
    hand = (5, 1, 1, 2, 2)
    view = replace(
        view,
        board=replace(board, ports=(port,)),
        roads=(Road(board.tile_edges[1][0], seat),),
        robber_tile=1,
        hand=hand,
        players=tuple(
            replace(p, resource_count=sum(hand) if p.player_id == seat else 6) for p in view.players
        ),
    )
    # Both hands can win if ore is available for a 2:1 trade. With 18 cards
    # held by rivals, it is possible all 17 ore outside our hand is there.
    finalists = np.array([[2, 0, 0, 2, 2], [2, 1, 1, 1, 1]])
    economy = NeuralEconomy(view, seat, hand)
    scores = inventory_values(economy.root, finalists)
    assert rerank_finalists(view, finalists, scores, economy=economy) == 1
    assert rerank_finalists(replace(view, bank=(0, 0, 0, 0, 1)), finalists, scores) == 0

    # An ore returned by this discard also makes the otherwise better city certain.
    with_spare_ore = replace(view, hand=(4, 1, 1, 2, 3))
    assert rerank_finalists(with_spare_ore, finalists, scores, economy=economy) == 0


def test_actor_timing_and_postdiscard_supply_on_shared_production_worlds():
    view = replace(discard_view(), bank=(0,) * 5)
    finalists = np.array([[0, 0, 0, 2, 3], [0, 0, 1, 2, 2]])
    immediate, bank = _next_purchase(view, finalists)
    np.testing.assert_array_equal(immediate[:, 0], finalists)
    np.testing.assert_array_equal(bank[:, 0], np.asarray(view.hand) - finalists)
    before_our_turn = replace(view.context, turn_owner=(view.player_id - 1) % 4)
    projected, stock = _next_purchase(replace(view, context=before_our_turn), finalists)
    # The current robber has to leave the ore tile. Every six in the 36 worlds
    # pays one ore if available. Only the second finalist put an ore into the bank.
    assert projected.shape == (2, 36, 5)
    assert (projected[0, :, 4] == 3).all()
    assert (projected[1, :, 4] == 3).sum() == 5
    np.testing.assert_array_equal(projected + stock, np.broadcast_to(view.hand, projected.shape))
