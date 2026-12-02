from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.immediate_turn_win import immediate_win_action


def _view(*, points=8):
    return Observation(
        0,
        BoardSpec.from_hexes(((0, 0),)),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 41),
        (PublicPlayer(0, points, 2, 1, played_knights=3),)
        + tuple(PublicPlayer(i, 2, 0, 0) for i in range(1, 4)),
        (1, 1, 0, 0, 0),
        (1, 0, 0, 0, 0),
        (),
        (),
        0,
        (Action("ROLL"), Action("PLAY_KNIGHT_CARD")),
    )


def test_exact_pre_roll_knight_must_exceed_the_largest_army_incumbent():
    view = _view()
    incumbent = replace(view.players[1], has_largest_army=True, played_knights=3)
    supported = replace(view, players=(view.players[0], incumbent, *view.players[2:]))
    assert immediate_win_action(supported) is supported.legal_actions[1]
    tied = replace(incumbent, played_knights=4)
    assert (
        immediate_win_action(replace(supported, players=(view.players[0], tied, *view.players[2:])))
        is None
    )


def test_road_must_beat_a_tie_against_the_road_incumbent():
    view = _view()
    road = Action("BUILD_ROAD", target=4)
    own = replace(view.players[0], longest_road=4)
    tied = replace(view.players[1], longest_road=5, has_longest_road=True)
    view = replace(
        view,
        context=replace(view.context, has_rolled=True),
        roads=tuple(Road(i, 0) for i in range(4)),
        players=(own, tied, *view.players[2:]),
        legal_actions=(road, Action("END_TURN")),
    )
    assert immediate_win_action(view) is None
    open_award = replace(tied, longest_road=0, has_longest_road=False)
    supported = replace(view, players=(own, open_award, *view.players[2:]))
    assert immediate_win_action(supported) is road


def test_only_own_known_points_and_the_standard_actor_turn_are_eligible():
    view = _view(points=7)
    assert immediate_win_action(view) is None
    known = replace(view, development=(1, 0, 0, 0, 1))
    assert immediate_win_action(known) is known.legal_actions[1]
    assert (
        immediate_win_action(replace(known, rules=replace(known.rules, victory_points=9))) is None
    )
    assert immediate_win_action(replace(known, context=replace(known.context, actor=1))) is None
