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


def _bank_trade_view(*, opponent_count=0, points=1):
    trade = Action(
        "MARITIME_TRADE",
        give=(4, 0, 0, 0, 0),
        receive=(0, 0, 0, 0, 1),
    )
    return _view(
        hand=(4, 0, 0, 1, 2),
        opponent_count=opponent_count,
        legal_actions=(Action("END_TURN"), trade),
        points=points,
    )


class _EndParent:
    def __init__(self):
        from colonist_rl.public_turn_planner import TurnPlannerConfig

        self.config = TurnPlannerConfig()
        self.evaluator = None
        self.gain_margin_micro = 250_000
        self.calls = 0
        self.last_plan = None

    def plan(self, view):
        from colonist_rl.public_turn_planner import SearchDiagnostics, TurnPlan

        self.calls += 1
        index = next(i for i, action in enumerate(view.legal_actions) if action.kind == "END_TURN")
        self.last_plan = TurnPlan(
            view.legal_actions[index],
            index,
            (),
            17,
            17,
            74,
            191,
            "insufficient_gain",
            "empty_beam",
            search_diagnostics=SearchDiagnostics(root_attempts=2, future_attempts=72),
        )
        return self.last_plan

    def propose(self, view):
        return None


def test_static_and_forecast_share_roots_but_forecast_selects_original_trade():
    from colonist_rl.public_round_forecast import PublicRoundOptionPolicy

    view = _bank_trade_view()
    static_parent, forecast_parent = _EndParent(), _EndParent()
    static = PublicRoundOptionPolicy(static_parent, mode="static")
    forecast = PublicRoundOptionPolicy(forecast_parent, mode="forecast")
    static_plan, forecast_plan = static.plan(view), forecast.plan(view)
    assert static_parent.calls == forecast_parent.calls == 1
    assert static_plan.first_action is view.legal_actions[0]
    assert forecast_plan.first_action is view.legal_actions[1]
    assert forecast_plan.root_index == 1
    assert forecast_plan.search_diagnostics is forecast_parent.last_plan.search_diagnostics
    assert (forecast_plan.nodes, forecast_plan.geometry_visits) == (74, 191)
    assert static.last_diagnostics["candidate_root_indices"] == [0, 1]
    assert forecast.last_diagnostics["candidate_root_indices"] == [0, 1]
    assert forecast.last_diagnostics["status"] == "public_round_forecast_trade"


def test_forecast_abstains_when_public_bank_endpoints_disagree():
    from colonist_rl.public_round_forecast import PublicRoundOptionPolicy

    view = _bank_trade_view(opponent_count=18)
    parent = _EndParent()
    policy = PublicRoundOptionPolicy(parent, mode="forecast")
    plan = policy.plan(view)
    assert plan is parent.last_plan
    assert plan.first_action is view.legal_actions[0]
    assert policy.last_diagnostics["status"] == "ambiguous_bank"


def test_one_anticipatory_trade_per_turn_then_reset_next_turn():
    from colonist_rl.public_round_forecast import PublicRoundOptionPolicy

    view = _bank_trade_view()
    parent = _EndParent()
    policy = PublicRoundOptionPolicy(parent, mode="forecast")
    assert policy.plan(view).first_action is view.legal_actions[1]
    assert policy.plan(view).first_action is view.legal_actions[0]
    assert policy.last_diagnostics["status"] == "turn_guard"
    next_turn = replace(view, context=replace(view.context, turn_number=6, version=9))
    assert policy.plan(next_turn).first_action is next_turn.legal_actions[1]
    assert parent.calls == 3


def test_raw_planned_action_never_enters_bank_comparison():
    from colonist_rl.public_round_forecast import PublicRoundOptionPolicy

    view = _bank_trade_view()
    parent = _EndParent()
    original = parent.plan

    def planned(observation):
        return replace(original(observation), reason="planned")

    parent.plan = planned
    policy = PublicRoundOptionPolicy(parent, mode="forecast")
    plan = policy.plan(view)
    assert plan is parent.last_plan or plan.reason == "planned"
    assert policy.last_diagnostics["status"] == "ineligible_parent"
