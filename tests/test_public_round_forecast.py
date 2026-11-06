"""Public one-round option arithmetic and original-root behavior, not strength."""

from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
)
from colonist_rl.public_turn_planner import (
    TurnPlannerConfig,
    _Geometry,
    _initial_projection,
    _Work,
)


def _view(
    *,
    board=None,
    hand=(0, 0, 0, 1, 3),
    own_vertex=0,
    extra_buildings=(),
    robber_tile=99,
    opponent_count=0,
    bank=None,
    beliefs=(),
    legal_actions=None,
    points=1,
):
    if board is None:
        board = BoardSpec.from_hexes(((0, 0),), ("WHEAT",), (6,))
    if legal_actions is None:
        legal_actions = (Action("END_TURN"),)
    own = PublicPlayer(0, points, sum(hand), 0)
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 1, turn_number=5, has_rolled=True),
        (
            own,
            PublicPlayer(1, 1, opponent_count, 0),
            PublicPlayer(2, 1, 0, 0),
            PublicPlayer(3, 1, 0, 0),
        ),
        hand,
        (0, 0, 0, 0, 0),
        (Building(own_vertex, 0), *extra_buildings),
        (),
        robber_tile,
        legal_actions,
        beliefs=beliefs,
        bank=bank,
    )


def _project(view):
    work = _Work(TurnPlannerConfig())
    geometry = _Geometry(view, work)
    state = _initial_projection(view)
    return state, geometry.describe(state)


def test_four_roll_six_probability_and_robber_block():
    from colonist_rl.public_round_forecast import TOTAL_ROLL_WEIGHT, point_affordability_mass

    view = _view()
    state, shape = _project(view)
    bank = (19, 19, 19, 18, 16)
    assert point_affordability_mass(view, state, shape, bank) == 36**4 - 31**4
    blocked = replace(view, robber_tile=0)
    blocked_state, blocked_shape = _project(blocked)
    assert point_affordability_mass(blocked, blocked_state, blocked_shape, bank) == 0
    assert TOTAL_ROLL_WEIGHT == 36**4


def test_same_roll_wheat_and_ore_are_correlated():
    from colonist_rl.public_round_forecast import point_affordability_mass

    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0)), ("WHEAT", "ORE"), (6, 6)
    )
    shared = min(set(board.tile_vertices[0]) & set(board.tile_vertices[1]))
    view = _view(board=board, own_vertex=shared, hand=(0, 0, 0, 1, 2))
    state, shape = _project(view)
    assert point_affordability_mass(view, state, shape, (19, 19, 19, 19, 19)) == (
        36**4 - 31**4
    )


def test_bank_shortage_denies_every_player_for_that_resource():
    from colonist_rl.public_round_forecast import point_affordability_mass

    view = _view(extra_buildings=(Building(2, 1),))
    state, shape = _project(view)
    assert point_affordability_mass(view, state, shape, (19, 19, 19, 1, 19)) == 0
    assert point_affordability_mass(view, state, shape, (19, 19, 19, 2, 19)) == (
        36**4 - 31**4
    )


def test_no_eligible_point_piece_or_site_has_zero_mass():
    from colonist_rl.public_round_forecast import point_affordability_mass

    view = _view()
    view = replace(
        view, players=(replace(view.players[0], cities_left=0, settlements_left=0), *view.players[1:])
    )
    state, shape = _project(view)
    assert point_affordability_mass(view, state, shape, (19, 19, 19, 19, 19)) == 0


def test_public_beliefs_tighten_bank_endpoints_without_hidden_hands():
    from colonist_rl.public_round_forecast import public_bank_bounds

    hand = (4, 0, 0, 1, 2)
    beliefs = (
        ResourceBelief(0, tuple(map(float, hand)), hand, hand, (0.0,) * 5, exact=True),
        ResourceBelief(1, (5.0, 0.0, 0.0, 0.0, 0.0), (5, 0, 0, 0, 0), (5, 0, 0, 0, 0), (0.0,) * 5, exact=True),
        ResourceBelief(2, (0.0,) * 5, (0,) * 5, (0,) * 5, (0.0,) * 5, exact=True),
        ResourceBelief(3, (0.0,) * 5, (0,) * 5, (0,) * 5, (0.0,) * 5, exact=True),
    )
    view = _view(hand=hand, opponent_count=5, beliefs=beliefs)
    state, _ = _project(view)
    lower, upper = public_bank_bounds(view, state)
    assert lower == upper == (10, 19, 19, 18, 17)
