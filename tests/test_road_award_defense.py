"""Exact road-award defense geometry, credible funding and point priorities."""

from dataclasses import replace

from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
)
from colonist_rl.public_turn_planner import _initial_projection
from colonist_rl.road_award_defense import assess_defense, defense_evaluator, minimum_defense

END = Action("END_TURN")
EXTEND = Action("BUILD_ROAD", 6)


def observation(
    *,
    own=5,
    rival=5,
    rival_cards=(1, 1, 0, 0, 0),
    rival_points=8,
    cut=False,
    bridge=False,
):
    edges = tuple((i, i + 1) for i in range(8)) + tuple((i, i + 1) for i in range(10, 18))
    if cut:
        edges += ((15, 2),)
    if bridge:
        rival_ids = (8, 9, 10, 11, 13)
    else:
        rival_ids = tuple(range(8, 8 + rival))
    if cut:
        rival_ids += (len(edges) - 1,)
    board = BoardSpec((), tuple((i, 0) for i in range(19)), edges, (), ())
    extend = Action("BUILD_ROAD", own)
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 29, turn_number=32, has_rolled=True),
        (
            PublicPlayer(0, 6, 4, 0, roads_left=15 - own, longest_road=own, has_longest_road=True),
            PublicPlayer(1, rival_points, sum(rival_cards), 0, longest_road=rival),
            PublicPlayer(2, 4, 0, 0, roads_left=0, settlements_left=0),
            PublicPlayer(3, 3, 0, 0, roads_left=0, settlements_left=0),
        ),
        (2, 2, 0, 0, 0),
        (0, 0, 0, 0, 0),
        (Building(0, 0), Building(10, 1)),
        (*tuple(Road(i, 0) for i in range(own)), *tuple(Road(i, 1) for i in rival_ids)),
        0,
        (END, extend),
        (
            ResourceBelief(
                1, tuple(map(float, rival_cards)), rival_cards, rival_cards, (0.0,) * 5, True
            ),
        ),
    )


def test_rival_tie_retains_award_and_preserves_cards():
    view = observation(rival=4)
    assert not assess_defense(view).threats
    assert minimum_defense(view) is None
    assert defense_evaluator(view) is None


def test_credible_winning_takeover_needs_only_one_paid_road():
    view = observation()
    assessment = assess_defense(view)
    assert any(t.game_winning and t.rival == 1 for t in assessment.threats)
    plan = minimum_defense(view, assessment)
    assert plan is not None
    assert plan.action is view.legal_actions[1]
    assert plan.net_cards == 2
    assert len(plan.steps) == 1
    evaluator = defense_evaluator(view)
    assert evaluator is not None
    assert evaluator(view, _initial_projection(view), 0) < -200_000_000


def test_single_bridge_may_gain_two_trail_segments():
    view = observation(rival=4, bridge=True)
    threats = assess_defense(view).threats
    assert any(t.roads == (12,) and t.length == 6 for t in threats)


def test_publicly_unfunded_geometry_is_not_a_threat():
    view = observation(rival_cards=(0, 0, 1, 1, 0))
    assert not assess_defense(view).threats


def test_reachable_settlement_cuts_holder_below_five():
    view = observation(own=6, rival=2, rival_cards=(1, 1, 1, 1, 0), cut=True)
    assessment = assess_defense(view)
    assert any(t.cut == 2 and t.holder_after is None for t in assessment.threats)
    plan = minimum_defense(view, assessment)
    assert plan is not None and plan.action == EXTEND
    assert plan.net_cards == 2


def test_only_an_existing_holder_can_use_defense():
    view = observation()
    no_award = replace(
        view, players=(replace(view.players[0], has_longest_road=False), *view.players[1:])
    )
    assert assess_defense(no_award) is None


def test_funded_existing_port_exchange_contributes_one_missing_road_card():
    view = observation(rival_cards=(3, 0, 0, 0, 0))
    assert not assess_defense(view).threats
    port = Port((10, 11), "WOOD", 2)
    with_port = replace(view, board=replace(view.board, ports=(port,)))
    assert any(t.game_winning for t in assess_defense(with_port).threats)


def test_cut_award_to_third_player_respects_their_next_playing_turn():
    view = observation(own=6, rival=2, rival_cards=(1, 1, 1, 1, 0), cut=True)
    extra = tuple((i, i + 1) for i in range(20, 25))
    board = replace(
        view.board,
        vertices=tuple((i, 0) for i in range(26)),
        edges=view.board.edges + extra,
    )
    third = replace(view.players[2], longest_road=5, victory_points=8)
    roads = view.roads + tuple(Road(i, 2) for i in range(len(view.board.edges), len(board.edges)))
    before = replace(
        view, board=board, roads=roads, players=(*view.players[:2], third, view.players[3])
    )
    assert any(
        t.cut == 2 and t.holder_after == 2 and t.game_winning
        for t in assess_defense(before).threats
    )

    own, assailant, _, spare = before.players
    after = replace(
        before,
        roads=tuple(replace(r, owner=3) if r.owner == 1 else r for r in before.roads),
        players=(own, replace(spare, player_id=1), third, replace(assailant, player_id=3)),
        buildings=tuple(replace(b, owner=3) if b.owner == 1 else b for b in before.buildings),
        beliefs=(replace(before.beliefs[0], player_id=3),),
    )
    cut = next(t for t in assess_defense(after).threats if t.cut == 2 and t.holder_after == 2)
    assert not cut.game_winning


def test_corrected_live_cut_can_remove_award_or_preserve_it_after_one_road():
    from catanatron.models.enums import ActionPrompt
    from catanatron.models.player import Color
    from catanatron.state_functions import build_road as record_road
    from catanatron.state_functions import build_settlement as record_settlement

    from colonist_rl.catanatron_topology import reconcile_road_award
    from colonist_rl.contracts import RESOURCES
    from colonist_rl.simulator import corrected_game
    from colonist_rl.training import _MatchDriver
    from tools.joint_strategy_match import ChanceTape
    from tools.road_defense_study import _live_witness

    env = corrected_game()
    env.reset(seed=7)
    state = env.game.state
    for color, building, edges in (
        (Color.RED, 10, ((9, 10), (2, 9), (1, 2), (1, 6), (6, 7))),
        (Color.BLUE, 22, ((22, 23), (6, 23))),
    ):
        state.board.build_settlement(color, building, initial_build_phase=True)
        record_settlement(state, color, building, True)
        for edge in edges:
            state.board.build_road(color, edge)
            record_road(state, color, edge, True)
    reconcile_road_award(state)
    red, blue = (state.color_to_index[color] for color in (Color.RED, Color.BLUE))
    state.is_initial_build_phase = False
    state.current_prompt = ActionPrompt.PLAY_TURN
    state.current_player_index = state.current_turn_index = red
    state.player_state[f"P{red}_HAS_ROLLED"] = True
    for seat, resources in ((red, RESOURCES[:2]), (blue, RESOURCES[:4])):
        before = [env._hand(p) for p in range(4)]
        for resource in resources:
            state.player_state[f"P{seat}_{resource}_IN_HAND"] += 1
            state.resource_freqdeck[RESOURCES.index(resource)] -= 1
        env._record_known_changes(before, "TEST_PUBLIC_GRANT", seat)
    env._refresh_actions()

    driver = _MatchDriver(env, red, 7, opponent_lineup=("heuristic",) * 3)
    root = driver.view
    assessment = assess_defense(root)
    cut = next(t for t in assessment.threats if t.rival == blue and t.cut == env._node_to_vertex[6])
    undefended = _live_witness(driver, cut, 6401)
    assert undefended["status"] == "played"
    assert undefended["holder"] is None

    plan = minimum_defense(root, assessment)
    assert plan is not None and plan.net_cards == 2 and len(plan.steps) == 1
    ChanceTape(6401, driver).step(driver, root, plan.action)
    defended = _live_witness(driver, replace(cut, holder_after=red), 6401)
    assert defended["status"] == "played"
    assert defended["holder"] == red
