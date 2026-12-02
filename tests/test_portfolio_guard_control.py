from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, DecisionContext, Observation, PublicPlayer
from tools.portfolio_guard_control import _guard


def test_portfolio_guard_picks_exact_pre_roll_knight_on_its_supported_menu():
    roll, knight = Action("ROLL"), Action("PLAY_KNIGHT_CARD")
    view = Observation(
        0,
        BoardSpec.from_hexes(((0, 0),)),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 101),
        (PublicPlayer(0, 8, 0, 1, played_knights=2),)
        + tuple(PublicPlayer(i, 2, 0, 0) for i in range(1, 4)),
        (0, 0, 0, 0, 0),
        (1, 0, 0, 0, 0),
        (),
        (),
        0,
        (roll, knight),
    )
    assert _guard(view) is knight
    assert _guard(replace(view, legal_actions=(knight,))) is None
    assert _guard(replace(view, context=replace(view.context, kind="MOVE_ROBBER"))) is None
    assert _guard(replace(view, context=replace(view.context, turn_owner=1))) is None
    assert _guard(replace(view, rules=replace(view.rules, victory_points=9))) is None
