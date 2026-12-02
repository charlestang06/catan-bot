"""Regression tests for two-turn public strategy interventions."""

from dataclasses import replace

from colonist_rl import short_pivot
from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    VisibleEvent,
)
from colonist_rl.short_pivot import (
    FEATURE_NAMES,
    Opportunity,
    ShortPivotModel,
    ShortPivotPolicy,
    find_opportunity,
)

BOARD = BoardSpec.standard(7)
END, BUY, ROLL = Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD"), Action("ROLL")
CITY = Action("BUILD_CITY", 0)


def position(turn=16):
    return Observation(
        0,
        BOARD,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, turn + 27, turn_number=turn, has_rolled=True),
        (PublicPlayer(0, 4, 6, 0), *tuple(PublicPlayer(i, 3, 0, 0) for i in range(1, 4))),
        (0, 0, 1, 2, 3),
        (0, 0, 0, 0, 0),
        (Building(0, 0),),
        (),
        next(tile.id for tile in BOARD.tiles if tile.number == 0),
        (END, BUY, CITY),
    )


class StubStrategy:
    def __init__(self, goal):
        self.goal = goal

    def act(self, view):
        return view.legal_actions[0 if self.goal == "raw" else -1]


def certain_switch():
    size = len(FEATURE_NAMES) + 1
    return ShortPivotModel((0.5,) + (0.0,) * (size - 1), ((0.0,) * size,) * size)


def test_exact_two_own_turns_and_cooldown(monkeypatch):
    monkeypatch.setattr(short_pivot, "GuardedStrategy", StubStrategy)
    policy = ShortPivotPolicy("raw", certain_switch())
    first = position()
    assert policy.act(first) is CITY
    assert policy.act(replace(first, legal_actions=(END, BUY))) is BUY
    next_turn = position(20)
    pre_roll = replace(
        next_turn,
        context=replace(next_turn.context, kind="TURN", has_rolled=False),
        legal_actions=(END, ROLL),
    )
    assert policy.act(pre_roll) is ROLL
    assert policy.act(next_turn) is CITY
    third = position(24)
    pre_roll = replace(
        third,
        context=replace(third.context, kind="TURN", has_rolled=False),
        legal_actions=(ROLL, BUY),
    )
    assert policy.act(pre_roll) is ROLL
    assert policy.act(third) is END
    assert policy.act(position(28)) is END
    assert policy.act(position(32)) is CITY
    audit = policy.audit()
    assert audit["trigger_count"] == 2
    assert audit["restored_count"] == 1
    assert audit["triggers"][0]["action"]["kind"] == "BUILD_CITY"
    assert audit["restores"][0]["turn"] == 24
    assert audit["restores"][0]["action"]["kind"] == "ROLL"


def test_agreement_or_tactical_proof_suppresses_entry():
    root = position()
    assert find_opportunity(root, "raw", CITY, CITY) is None
    chance = find_opportunity(root, "raw", END, CITY)
    assert isinstance(chance, Opportunity) and "point_build" in chance.tags
    at_nine = replace(root, players=(replace(root.players[0], victory_points=9), *root.players[1:]))
    assert find_opportunity(at_nine, "raw", END, CITY) is None


def test_immediate_win_preempts_active_alternative():
    root = position()
    policy = ShortPivotPolicy("raw", certain_switch())
    chance = find_opportunity(root, "raw", END, CITY)
    policy._enter(root, chance, 0.5, 0.0)
    at_nine = replace(root, players=(replace(root.players[0], victory_points=9), *root.players[1:]))
    assert policy.act(at_nine) is CITY


def test_detects_a_point_build_funded_by_the_current_public_roll():
    root = position()
    events = (
        VisibleEvent(40, "DICE_ROLL", actor=0, count=6),
        VisibleEvent(40, "ROLL", actor=0, recipient=0, receive=(0, 0, 0, 0, 1)),
    )
    funded = find_opportunity(replace(root, events=events), "raw", END, CITY)
    assert funded is not None and "newly_affordable" in funded.tags
    rival_gain = (events[0], replace(events[1], recipient=1))
    unrelated = find_opportunity(replace(root, events=rival_gain), "raw", END, CITY)
    assert unrelated is not None and "newly_affordable" not in unrelated.tags


def test_uncertainty_withholds_an_otherwise_large_predicted_advantage(monkeypatch):
    monkeypatch.setattr(short_pivot, "GuardedStrategy", StubStrategy)
    weights = certain_switch().coefficients
    size = len(weights)
    covariance = ((0.36,) + (0.0,) * (size - 1),) + ((0.0,) * size,) * (size - 1)
    policy = ShortPivotPolicy("raw", ShortPivotModel(weights, covariance))
    assert policy.act(position()) is END
    assert policy.audit()["scored"] == 1
    assert policy.audit()["trigger_count"] == 0
