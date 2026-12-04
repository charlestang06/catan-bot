from dataclasses import replace

import pytest

from colonist_rl.contracts import ZERO, Building, ResourceBelief, Road
from colonist_rl.planner.rival_purchase import forecast_rival_purchase
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.simulator import corrected_game


def position(hand, *, roads=2):
    view = corrected_game().reset(7)
    shape = board_production(view.board)
    home = next(v for v in range(len(view.board.vertices)) if v not in shape.ports)
    graph = shape.edges_by_neighbor
    mid = next(iter(graph[home]))
    target = next(v for v in graph[mid] if v != home)
    path = (Road(graph[home][mid], 1), Road(graph[mid][target], 1))[:roads]
    return (
        replace(
            view,
            player_id=0,
            hand=ZERO,
            buildings=(Building(home, 1),),
            roads=path,
            bank=None,
            players=tuple(
                replace(
                    p,
                    resource_count=sum(hand) if p.player_id == 1 else 0,
                    victory_points=2,
                    roads_left=15 - len(path) if p.player_id == 1 else 15,
                )
                for p in view.players
            ),
            beliefs=(ResourceBelief(1, hand, hand, hand, ZERO, exact=True),),
        ),
        home,
        mid,
        target,
    )


def test_disclosed_payment_changes_the_same_named_site_and_neighbor():
    view, home, mid, target = position((0, 2, 1, 2, 0))
    wheat, wood = (0, 0, 0, 1, 0), (1, 0, 0, 0, 0)
    before = forecast_rival_purchase(view, 1, required=wheat)
    after = forecast_rival_purchase(view, 1, required=wheat, give=wheat, receive=wood)
    assert before.support == after.support == 1
    assert before.closure_probability(view.board, target) == 0
    exact = after.probability("BUILD_SETTLEMENT", target)
    assert exact > 0.5 and after.closure_probability(view.board, target) == exact
    neighbor = next(v for v in board_production(view.board).edges_by_neighbor[target] if v != mid)
    assert after.closure_probability(view.board, neighbor) == exact
    assert (
        after.closure_probability(view.board, home)
        == after.closure_probability(view.board, mid)
        == 0
    )
    assert sum(p for _, _, p in after.purchases) == pytest.approx(1)
    impossible = forecast_rival_purchase(view, 1, give=(0, 0, 0, 0, 3), receive=wood)
    assert not impossible.support and impossible.expected_points == 0


def test_one_funded_road_can_close_the_site_but_a_bare_road_cannot():
    view, _, _, target = position((2, 2, 1, 1, 0), roads=1)
    funded = forecast_rival_purchase(view, 1)
    assert funded.probability("BUILD_SETTLEMENT") == 0
    assert funded.probability("BUILD_ROAD") >= dict(funded.settlements)[target] > 0
    bare = forecast_rival_purchase(position((1, 1, 0, 0, 0), roads=1)[0], 1)
    assert bare.probability("BUILD_ROAD") > 0
    assert bare.closure_probability(view.board, target) == 0
    no_pieces = replace(
        view,
        players=tuple(
            replace(p, settlements_left=0) if p.player_id == 1 else p for p in view.players
        ),
    )
    assert not forecast_rival_purchase(no_pieces, 1).settlements


def test_a_road_changes_saving_vs_a_card_without_blocking_the_rival_site():
    view, _, mid, target = position((0, 2, 5, 0, 2))
    graph = board_production(view.board).edges_by_neighbor
    next_edge = next(e for v, e in graph[target].items() if v != mid)
    before = forecast_rival_purchase(view, 1)
    after = forecast_rival_purchase(replace(view, roads=view.roads + (Road(next_edge, 0),)), 1)
    assert before.probability("BUY_DEVELOPMENT_CARD") < after.probability("BUY_DEVELOPMENT_CARD")
    assert before.probability("END_TURN") > after.probability("END_TURN")
    assert not before.settlements and not after.settlements


def test_bank_and_seat_specific_public_bounds_limit_conversions():
    hand = (0, 1, 1, 1, 4)
    view, _, _, target = position(hand)
    supply = view.rules.bank_resources
    bank = tuple(s - h for s, h in zip(supply, hand, strict=True))
    plentiful = replace(view, bank=bank)
    barren = replace(view, hand=(bank[0], 0, 0, 0, 0), bank=(0, *bank[1:]))
    assert forecast_rival_purchase(plentiful, 1).closure_probability(view.board, target) > 0
    assert forecast_rival_purchase(barren, 1).closure_probability(view.board, target) == 0
    # With one 'unknown' rival, the observed bank and our own hand recover its exact contents.
    assert forecast_rival_purchase(replace(plentiful, beliefs=()), 1) == forecast_rival_purchase(
        plentiful, 1
    )
    assert not forecast_rival_purchase(replace(plentiful, bank=supply), 1).support


def test_a_roll_can_fund_a_claim_and_the_same_future_is_used_twice():
    view, home, _, target = position((1, 1, 1, 1, 0))
    shape = board_production(view.board)
    site_tiles = [t for t, vertices in enumerate(view.board.tile_vertices) if home in vertices]
    tile = next(
        t for t in site_tiles if view.board.tiles[t].resource in ("WOOD", "BRICK", "SHEEP", "WHEAT")
    )
    resource = ("WOOD", "BRICK", "SHEEP", "WHEAT").index(view.board.tiles[tile].resource)
    hand = tuple(int(i < 4 and i != resource) for i in range(5))
    view, _, _, _ = position(hand)
    view = replace(
        view, robber_tile=next(t for t in range(len(view.board.tiles)) if t not in site_tiles)
    )
    assert shape.pips[home, resource] > 0
    assert forecast_rival_purchase(view, 1).closure_probability(view.board, target) == 0
    future = forecast_rival_purchase(view, 1, rolls=1)
    assert 0 < future.closure_probability(view.board, target) <= shape.pips[home, resource] / 36
    assert future == forecast_rival_purchase(view, 1, rolls=1)
    with pytest.raises(ValueError, match="table round"):
        forecast_rival_purchase(view, 1, rolls=25)
