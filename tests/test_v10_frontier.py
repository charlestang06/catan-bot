from dataclasses import replace
from itertools import pairwise

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from colonist_rl.planner.race_to_ten import _trail_length
from colonist_rl.planner.v10_frontier import _robust_value, choose_frontier
from colonist_rl.settlement_sites import connectable_road_edges


def test_blocking_highest_target_rewards_an_independent_fallback():
    neighbors = [{1: 0}, {0: 0}, {}, {}]
    same_frontier = [(0, 2.0, 0.75), (1, 1.9, 0.75)]
    separate_frontiers = [(0, 2.0, 0.75), (2, 1.9, 0.75)]
    assert _robust_value(separate_frontiers, neighbors) > _robust_value(same_frontier, neighbors)
    secure = [(0, 2.0, 0.0), (1, 1.9, 0.75)]
    assert _robust_value(secure, neighbors) == 2.0


def test_paid_road_claims_two_points_even_when_another_road_reaches_open_land():
    board = BoardSpec.from_hexes([(0, 0), (1, 0), (0, 1)], ["WOOD", "BRICK", "WHEAT"], [5, 9, 4])
    vertices = board.tile_vertices[0]
    edges = {tuple(sorted(edge)): i for i, edge in enumerate(board.edges)}
    built = tuple(
        Road(edges[tuple(sorted((a, b)))], 0)
        for a, b in pairwise(vertices[:5])
    )
    home = Building(vertices[0], 0)
    connected = connectable_road_edges(board, (home,), built, 0)
    raw = tuple(board.edges[road.edge] for road in built)
    branch = next(
        Action("BUILD_ROAD", target=e)
        for e in sorted(connected)
        if _trail_length((*raw, board.edges[e]), frozenset()) == 4
    )
    extension = next(
        Action("BUILD_ROAD", target=e)
        for e in sorted(connected)
        if _trail_length((*raw, board.edges[e]), frozenset()) == 5
    )
    players = (
        PublicPlayer(0, 4, 6, 0, longest_road=4),
        *[PublicPlayer(i, 3, 3, 0) for i in (1, 2, 3)],
    )
    view = Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 100, 36, True),
        players,
        (2, 2, 1, 1, 0),
        ZERO,
        (home,),
        built,
        0,
        (branch, extension),
    )
    assert choose_frontier(view, branch, phase="paid") is extension
    assert choose_frontier(view, branch, phase="opening") is branch
    assert choose_frontier(replace(view, legal_actions=(branch,)), branch) is branch


def test_opening_returns_a_legal_edge_and_keeps_other_moves():
    from colonist_rl.simulator import FourPlayerGame

    env = FourPlayerGame(corrected_topology=True)
    initial = env.reset(seed=84190761)
    assert choose_frontier(initial, initial.legal_actions[0]) is initial.legal_actions[0]
    road = env.step(initial.legal_actions[0]).observation
    assert road.context.kind == "BUILD_INITIAL_ROAD"
    incumbent = road.legal_actions[0]
    assert choose_frontier(road, incumbent, phase="opening") in road.legal_actions
    assert choose_frontier(road, incumbent, phase="paid") is incumbent
