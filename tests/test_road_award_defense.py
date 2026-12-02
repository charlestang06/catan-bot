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
