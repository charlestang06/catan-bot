"""Public route catalogs and the bounded additive planner term."""

from dataclasses import replace

from colonist_rl.board import BoardSpec, Port, RulesConfig, Tile
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.destination_roads import DestinationRoadPolicy, destination_evaluator
from colonist_rl.public_turn_planner import _initial_projection


def _graph(edges, tiles, ports=()):
    n = 1 + max(max(edge) for edge in edges)
    return BoardSpec(
        tuple(Tile(i, i, 0, resource, number) for i, (_, resource, number) in enumerate(tiles)),
        tuple((vertex, 0) for vertex in range(n)),
        edges,
        tuple((vertex,) for vertex, _, _ in tiles),
        tuple(() for _ in tiles),
        ports=ports,
    )


_OWN_ROAD = (Road(0, 0),)


def _view(board, *, roads=_OWN_ROAD, hand=(2, 2, 1, 1, 0), players=None, buildings=None):
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 10, has_rolled=True),
        players
        or (PublicPlayer(0, 2, sum(hand), 0), *(PublicPlayer(i, 2, 0, 0) for i in (1, 2, 3))),
        hand,
        (0, 0, 0, 0, 0),
        buildings or (Building(0, 0),),
        roads,
        -1,
        (Action("BUILD_ROAD", 1), Action("END_TURN")),
        bank=tuple(19 - h for h in hand),
    )


def test_catalog_prices_actual_three_road_settlement_recipe_and_remaining_route():
    board = _graph(
        ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5)),
        ((0, "WOOD", 8), (4, "WHEAT", 6), (5, "ORE", 6)),
    )
    view = _view(board, hand=(4, 4, 1, 1, 0))
    evaluator = destination_evaluator(view)
    assert evaluator is not None
    destination = next(d for d in evaluator.destinations if d.vertex == 4)
    assert destination.routes == ((1, 2, 3),)
    assert all(d.vertex != 5 for d in evaluator.destinations)

    root = _initial_projection(view)
    target = evaluator.best_intent(root)
    assert target.vertex == 4
    assert target.remaining_cost == (4, 4, 1, 1, 0)
    built = replace(root, roads=(*root.roads, Road(1, 0)), hand=(3, 3, 1, 1, 0), roads_left=14)
    assert evaluator.best_intent(built).remaining_cost == (3, 3, 1, 1, 0)
    assert evaluator(view, root, 520_000) == 520_000
    assert evaluator(view, built, 520_000) > 520_000


def test_reaching_a_target_through_an_opponent_blocker_is_unavailable():
    board = _graph(
        ((0, 1), (1, 2), (2, 3), (3, 4)),
        ((0, "WOOD", 8), (4, "WHEAT", 6)),
    )
    base = _view(board)
    assert destination_evaluator(base) is not None
    assert destination_evaluator(replace(base, buildings=(*base.buildings, Building(2, 1)))) is None


def test_port_production_payoff_and_rival_adjacent_settlement_risk():
    edges = ((0, 1), (1, 2), (1, 3), (3, 4), (4, 5), (5, 6))
    tiles = ((0, "WOOD", 6), (2, "WHEAT", 5), (3, "WHEAT", 5))
    # Control the port only on target 2, with 5 expected wood pips to exchange.
    board = _graph(edges, tiles, (Port((2, 6), "WOOD", 2),))
    view = _view(board)
    uncontested = destination_evaluator(view)
    two = next(d for d in uncontested.destinations if d.vertex == 2)
    three = next(d for d in uncontested.destinations if d.vertex == 3)
    assert two.port_gain > 0
    assert two.payoff > three.payoff
    enemy = replace(view.players[1], resource_count=5)
    rival_view = replace(
        view,
        roads=(*view.roads, Road(4, 1), Road(5, 1)),
        buildings=(*view.buildings, Building(6, 1)),
        players=(view.players[0], enemy, *view.players[2:]),
        bank=None,
    )
    contested = destination_evaluator(rival_view)
    assert next(d for d in contested.destinations if d.vertex == 3).rival_roads == 0
    assert (
        next(d for d in contested.destinations if d.vertex == 2).contest
        < next(d for d in contested.destinations if d.vertex == 3).contest
    )


def test_immediate_winning_city_is_same_original_menu_object():
    board = _graph(((0, 1), (1, 2)), ((2, "WOOD", 8),))
    base = _view(board, hand=(1, 1, 0, 2, 3))
    city = Action("BUILD_CITY", 0)
    view = replace(
        base,
        players=(replace(base.players[0], victory_points=9), *base.players[1:]),
        legal_actions=(*base.legal_actions, city),
    )
    assert DestinationRoadPolicy().act(view) is city
