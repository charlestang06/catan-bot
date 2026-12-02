"""Check public strategy switches, including first decisions and tactical priority."""

from dataclasses import replace

import pytest

from colonist_rl import midgame_router
from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer
from colonist_rl.midgame_router import (
    FEATURE_NAMES,
    MIN_TURN,
    MidgameModel,
    MidgameRouter,
    midgame_features,
)

BOARD = BoardSpec.standard(12)
BUY = Action("BUY_DEVELOPMENT_CARD")
END = Action("END_TURN")


def position(turn_number=MIN_TURN, *, points=4, legal=(END, BUY)):
    return Observation(
        0,
        BOARD,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 30, turn_number=turn_number, has_rolled=True),
        tuple(PublicPlayer(i, points if i == 0 else 4, 3, 0) for i in range(4)),
        (0, 0, 1, 1, 1),
        (0, 0, 0, 0, 0),
        (Building(0, 0),),
        (),
        next(t.id for t in BOARD.tiles if t.number == 0),
        legal,
    )


def model(*, scale=1.0, uncertainty=0.0):
    n = len(FEATURE_NAMES) + 1
    covariance = tuple(
        tuple(uncertainty**2 if i == j == 0 else 0.0 for j in range(n)) for i in range(n)
    )
    return MidgameModel((0.0, scale, *((0.0,) * (n - 2))), covariance)


class StubStrategy:
    def __init__(self, goal):
        self.goal = goal

    def act(self, view):
        return view.legal_actions[0 if self.goal == "raw" else -1]


def test_reconsiders_once_per_turn_and_requires_cooldown_and_drift(monkeypatch):
    monkeypatch.setattr(midgame_router, "GuardedStrategy", StubStrategy)
    monkeypatch.setattr(
        midgame_router,
        "midgame_features",
        lambda view: (view.hand[0] / 100 - 0.25, *((0.0,) * (len(FEATURE_NAMES) - 1))),
    )
    router = MidgameRouter("raw", model())

    def act(turn, score):
        view = position(turn)
        return router.act(replace(view, hand=(score, *view.hand[1:])))

    assert act(MIN_TURN - 4, 35) is END
    assert act(MIN_TURN, 35) is BUY
    assert act(MIN_TURN, 10) is BUY
    assert act(MIN_TURN + 4, 9) is BUY
    assert act(MIN_TURN + 12, 16) is BUY
    assert act(MIN_TURN + 16, 9) is END
    audit = router.audit()
    assert audit["active_goal"] == "raw"
    assert audit["switch_count"] == 2
    assert [check["reason"] for check in audit["checks"]] == [
        "switch",
        "cooldown",
        "reversal_drift",
        "switch",
    ]


def test_uncertainty_abstains_and_never_evaluates_on_a_forced_prompt(monkeypatch):
    monkeypatch.setattr(midgame_router, "GuardedStrategy", StubStrategy)
    monkeypatch.setattr(
        midgame_router, "midgame_features", lambda view: (1.0,) * len(FEATURE_NAMES)
    )
    router = MidgameRouter("raw", model(scale=0.15, uncertainty=0.20))
    forced = Action("MOVE_ROBBER", 1)
    root = position()
    prompt = replace(
        root, context=replace(root.context, kind="MOVE_ROBBER"), legal_actions=(forced,)
    )
    assert router.act(prompt) is forced
    assert not router.audit()["checks"]
    assert router.act(root) is END
    assert router.audit()["checks"][0]["reason"] == "uncertain"


def test_preserves_guaranteed_win_and_checks_no_later_action_that_turn(monkeypatch):
    root = position(points=9, legal=(END, Action("BUILD_CITY", 0), BUY))
    root = replace(root, hand=(0, 0, 1, 2, 3))
    router = MidgameRouter("raw", model())
    assert router.act(root) is root.legal_actions[1]
    later = replace(root, legal_actions=(END, BUY))
    monkeypatch.setattr(midgame_router, "midgame_features", lambda _: pytest.fail("checked twice"))
    assert router.act(later) in later.legal_actions
    assert [row["reason"] for row in router.audit()["checks"]] == ["winning_route"]


def test_features_use_only_permitted_public_data_and_own_cards():
    root = position()
    before = midgame_features(root)
    assert len(before) == len(FEATURE_NAMES)
    assert all(-1 <= value <= 1 for value in before)
    assert midgame_features(replace(root, bank=(0, 0, 0, 0, 0))) == before
    more_knights = midgame_features(replace(root, development=(1, 0, 0, 0, 0)))
    assert more_knights[FEATURE_NAMES.index("army_leverage")] > before[0]
    empty_hand = midgame_features(replace(root, hand=(0, 0, 0, 0, 0)))
    assert empty_hand[FEATURE_NAMES.index("development_readiness")] < before[2]


def test_proved_trade_and_city_route_keeps_current_strategy(monkeypatch):
    from colonist_rl.board import Port
    from colonist_rl.turn_win_search import search_turn_win

    board = replace(
        BoardSpec.from_hexes(((0, 0),)),
        ports=(Port((0, 1), "SHEEP", 2),),
    )
    trade = Action("MARITIME_TRADE", give=(0, 0, 2, 0, 0), receive=(0, 0, 0, 1, 0))
    root = position(points=9, legal=(trade, END))
    root = replace(
        root,
        board=board,
        robber_tile=0,
        players=(replace(root.players[0], resource_count=7), *root.players[1:]),
        hand=(0, 0, 4, 0, 3),
    )
    proof = search_turn_win(root).proof
    assert proof is not None
    assert proof.route == (trade, trade, Action("BUILD_CITY", 0))
    monkeypatch.setattr(midgame_router, "GuardedStrategy", StubStrategy)
    monkeypatch.setattr(midgame_router, "midgame_features", lambda _: pytest.fail("scored proof"))
    router = MidgameRouter("raw", model())
    assert router.act(root) is trade
    assert router.audit()["checks"][0]["reason"] == "winning_route"


def test_cross_fit_excludes_both_profiles_of_the_held_out_board():
    from tools.midgame_pivot_study import CHANCE_STREAMS, cross_fit

    rows = []
    for board in range(4):
        for profile in ("raw", "knight_city"):
            outcomes = {"raw": {"won": True}, "knight_city": {"won": False}}
            rows.append(
                {
                    "board": board,
                    "profile": profile,
                    "features": (board / 4,) * len(FEATURE_NAMES),
                    "seat": board,
                    "turn": 16,
                    "table": "heuristics",
                    "placement": "raw",
                    "checkpoint": 16,
                    "first_actions": {"raw": 0, "knight_city": 1},
                    "pairs": [{"outcomes": outcomes}] * CHANCE_STREAMS,
                }
            )
    changed = [
        row
        | {
            "pairs": [{"outcomes": {"raw": {"won": False}, "knight_city": {"won": True}}}]
            * CHANCE_STREAMS
        }
        if row["board"] == 0
        else row
        for row in rows
    ]
    before = cross_fit(rows)["predictions"]
    after = cross_fit(changed)["predictions"]
    for original, updated in zip(before, after, strict=True):
        if original["board"] == 0:
            keys = ("mean", "stderr", "target", "reason")
            assert {k: original[k] for k in keys} == {k: updated[k] for k in keys}
        else:
            assert original["mean"] != updated["mean"]
