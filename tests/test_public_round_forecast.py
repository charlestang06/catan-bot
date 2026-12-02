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
    Road,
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
    roads=(),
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
        roads,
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


def test_batched_mass_matches_scalar_across_correlated_production_and_bank_shortage():
    from colonist_rl.public_round_forecast import (
        batch_point_affordability_masses,
        point_affordability_mass,
    )

    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0), (0, 1)),
        ("WHEAT", "ORE", "SHEEP"),
        (6, 6, 8),
    )
    shared = min(set(board.tile_vertices[0]) & set(board.tile_vertices[1]))
    view = _view(
        board=board,
        own_vertex=shared,
        hand=(0, 0, 0, 1, 2),
        extra_buildings=(Building(2, 1),),
    )
    state, shape = _project(view)
    banks = (
        (19, 19, 19, 0, 0),
        (19, 19, 19, 1, 1),
        (19, 19, 19, 2, 2),
        (19, 19, 19, 19, 19),
    )
    scenarios = tuple((state, shape, bank) for bank in banks)
    assert batch_point_affordability_masses(view, scenarios) == tuple(
        point_affordability_mass(view, state, shape, bank) for bank in banks
    )


def test_batched_mass_matches_scalar_for_city_settlement_robber_and_no_goal():
    from colonist_rl.public_round_forecast import (
        batch_point_affordability_masses,
        point_affordability_mass,
    )

    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0)), ("WHEAT", "DESERT"), (6, 0)
    )
    city = _view(board=board, robber_tile=1, hand=(0, 0, 0, 1, 3))
    settlement = _view(
        board=board,
        robber_tile=1,
        hand=(1, 1, 1, 0, 0),
        roads=(Road(0, 0), Road(1, 0)),
    )
    no_goal = replace(
        city,
        players=(replace(city.players[0], cities_left=0, settlements_left=0), *city.players[1:]),
    )
    ready = replace(city, hand=(0, 0, 0, 2, 3),
                    players=(replace(city.players[0], resource_count=5), *city.players[1:]))
    views = (city, settlement, no_goal, ready, replace(city, robber_tile=0))
    for observation in views:
        state, shape = _project(observation)
        scenarios = (
            (state, shape, (19, 19, 19, 0, 0)),
            (state, shape, (19, 19, 19, 19, 19)),
        )
        assert batch_point_affordability_masses(observation, scenarios) == tuple(
            point_affordability_mass(observation, projected, projected_shape, bank)
            for projected, projected_shape, bank in scenarios
        )


def test_batched_mass_chunks_more_than_sixteen_endpoint_scenarios():
    from colonist_rl.public_round_forecast import (
        batch_point_affordability_masses,
        point_affordability_mass,
    )

    view = _view(hand=(0, 0, 0, 1, 3))
    state, shape = _project(view)
    scenarios = tuple(
        (state, shape, (19, 19, 19, wheat, 19)) for wheat in range(20)
    )
    assert batch_point_affordability_masses(view, scenarios) == tuple(
        point_affordability_mass(view, projected, projected_shape, bank)
        for projected, projected_shape, bank in scenarios
    )


def test_resourcewise_mass_matches_both_exact_references_across_bank_and_hand_scenarios():
    from colonist_rl.public_round_forecast import (
        batch_point_affordability_masses,
        point_affordability_mass,
        resourcewise_point_affordability_masses,
    )

    board = BoardSpec.from_hexes(
        ((0, 0), (1, 0), (0, 1)),
        ("WHEAT", "ORE", "SHEEP"),
        (6, 6, 8),
    )
    shared = min(set(board.tile_vertices[0]) & set(board.tile_vertices[1]))
    view = _view(
        board=board,
        own_vertex=shared,
        hand=(0, 0, 0, 1, 2),
        extra_buildings=(Building(2, 1),),
    )
    state, shape = _project(view)
    # Twenty endpoint scenarios cross the old 16-scenario chunk boundary. Vary
    # public bank stock and candidate hand while keeping the public board fixed.
    scenarios = tuple(
        (
            replace(state, hand=(0, 0, 0, 1 + i % 2, 2 + i % 2)),
            shape,
            (19, 19, 19, i, (3 * i) % 20),
        )
        for i in range(20)
    )
    scalar = tuple(
        point_affordability_mass(view, projected, projected_shape, bank)
        for projected, projected_shape, bank in scenarios
    )
    assert resourcewise_point_affordability_masses(view, scenarios) == scalar
    assert batch_point_affordability_masses(view, scenarios) == scalar


def test_resourcewise_mass_matches_scalar_for_robber_seven_ready_and_recipe_modes():
    from colonist_rl.public_round_forecast import (
        TOTAL_ROLL_WEIGHT,
        batch_point_affordability_masses,
        point_affordability_mass,
        resourcewise_point_affordability_masses,
    )

    base = _view()
    settlement = _view(
        hand=(1, 1, 1, 0, 0),
        roads=(Road(0, 0), Road(1, 0)),
    )
    no_goal = replace(
        base,
        players=(
            replace(base.players[0], cities_left=0, settlements_left=0),
            *base.players[1:],
        ),
    )
    ready = replace(
        base,
        hand=(0, 0, 0, 2, 3),
        players=(replace(base.players[0], resource_count=5), *base.players[1:]),
    )
    for view in (base, settlement, no_goal, ready, replace(base, robber_tile=0)):
        state, shape = _project(view)
        scenarios = tuple(
            (state, shape, (19, 19, 19, wheat, ore))
            for wheat, ore in ((0, 0), (1, 1), (2, 2), (19, 19))
        )
        scalar = tuple(
            point_affordability_mass(view, projected, projected_shape, bank)
            for projected, projected_shape, bank in scenarios
        )
        assert resourcewise_point_affordability_masses(view, scenarios) == scalar
        assert batch_point_affordability_masses(view, scenarios) == scalar
        if view is ready:
            assert scalar == (TOTAL_ROLL_WEIGHT,) * len(scenarios)
        if view is no_goal or view.robber_tile == 0:
            assert scalar == (0,) * len(scenarios)


def test_resourcewise_mass_rejects_unbounded_scenarios():
    import pytest

    from colonist_rl.public_round_forecast import resourcewise_point_affordability_masses

    view = _view()
    state, shape = _project(view)
    scenarios = ((state, shape, (19, 19, 19, 19, 19)),) * 43
    with pytest.raises(ValueError, match="42"):
        resourcewise_point_affordability_masses(view, scenarios)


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


def test_forecast_reuses_resourcewise_endpoint_masses_once_with_scalar_exact_diagnostics(monkeypatch):
    from colonist_rl import public_round_forecast as module
    from colonist_rl.public_turn_planner import _root_transition

    view = _bank_trade_view()
    calls = []
    original = module.resourcewise_point_affordability_masses

    def counted(observation, scenarios):
        calls.append(scenarios)
        return original(observation, scenarios)

    monkeypatch.setattr(module, "resourcewise_point_affordability_masses", counted)
    parent = _EndParent()
    policy = module.PublicRoundOptionPolicy(parent, mode="forecast")
    plan = policy.plan(view)
    assert parent.calls == 1
    assert len(calls) == 1
    assert len(calls[0]) == 2 * len(policy.last_diagnostics["candidate_roots"])
    initial, shape = _project(view)
    work = _Work(TurnPlannerConfig())
    geometry = _Geometry(view, work)
    for row in policy.last_diagnostics["candidate_roots"]:
        action = view.legal_actions[row["index"]]
        projected = _root_transition(view, initial, action, shape)
        projected_shape = geometry.describe(projected)
        bank_delta = tuple(give - receive for give, receive in zip(action.give, action.receive))
        for endpoint, mass_key, score_key in (
            (initial.bank_lower, "low_mass", "low_score_micro"),
            (initial.bank_upper, "high_mass", "high_score_micro"),
        ):
            bank = tuple(endpoint[i] + bank_delta[i] for i in range(5))
            mass = module.point_affordability_mass(view, projected, projected_shape, bank)
            assert row[mass_key] == mass
            assert row[score_key] == row["static_score_micro"] + (
                50_000_000 * mass // module.TOTAL_ROLL_WEIGHT
            )
    assert plan.first_action is view.legal_actions[plan.root_index]


def test_forecast_wrapper_matches_v2_batch_reference_and_keeps_original_roots(monkeypatch):
    from colonist_rl import public_round_forecast as module

    view = _bank_trade_view()
    v2_parent = _EndParent()
    v3_parent = _EndParent()
    with monkeypatch.context() as patch:
        patch.setattr(
            module,
            "resourcewise_point_affordability_masses",
            module.batch_point_affordability_masses,
        )
        v2_policy = module.PublicRoundOptionPolicy(v2_parent, mode="forecast")
        v2_plans = (v2_policy.plan(view), v2_policy.plan(view))
        v2_diagnostics = [
            {key: value for key, value in v2_policy.last_diagnostics.items() if key != "wrapper_time_ns"}
        ]
        next_turn = replace(view, context=replace(view.context, turn_number=6, version=9))
        v2_plans += (v2_policy.plan(next_turn),)
        v2_diagnostics.append({
            key: value for key, value in v2_policy.last_diagnostics.items()
            if key != "wrapper_time_ns"
        })

    v3_policy = module.PublicRoundOptionPolicy(v3_parent, mode="forecast")
    v3_plans = (v3_policy.plan(view), v3_policy.plan(view))
    assert v3_policy.last_diagnostics["status"] == "turn_guard"
    v3_diagnostics = [
        {key: value for key, value in v3_policy.last_diagnostics.items() if key != "wrapper_time_ns"}
    ]
    v3_plans += (v3_policy.plan(next_turn),)
    v3_diagnostics.append({
        key: value for key, value in v3_policy.last_diagnostics.items()
        if key != "wrapper_time_ns"
    })
    assert v2_parent.calls == v3_parent.calls == 3
    assert v3_plans == v2_plans
    assert v3_diagnostics == v2_diagnostics
    for plan, observation in zip(v3_plans, (view, view, next_turn)):
        assert plan.first_action is observation.legal_actions[plan.root_index]
        assert (plan.nodes, plan.geometry_visits) == (74, 191)


def test_forecast_abstains_to_raw_end_for_nonstandard_root_menu():
    from colonist_rl.public_round_forecast import PublicRoundOptionPolicy

    view = _bank_trade_view()
    oversized = replace(view, legal_actions=(view.legal_actions[0],) + (view.legal_actions[1],) * 21)
    parent = _EndParent()
    policy = PublicRoundOptionPolicy(parent, mode="forecast")
    plan = policy.plan(oversized)
    assert plan is parent.last_plan
    assert plan.first_action is oversized.legal_actions[0]
    assert policy.last_diagnostics["status"] == "too_many_public_roots"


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
