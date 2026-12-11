from dataclasses import replace
from types import SimpleNamespace

from catan_bot.adapters.colonist.v13_live import LiveV13
from catan_bot.board import BoardSpec, RulesConfig
from catan_bot.contracts import Action, DecisionContext, Observation, PublicPlayer, Road
from catan_bot.immediate_turn_win import immediate_win_action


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


def test_live_v13_takes_a_winning_knight_before_using_a_cached_roll():
    view = _view()
    roll, knight = view.legal_actions
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    policy.ordinary = view, roll
    assert policy.propose_quote(view, history=None) is None
    assert policy.act(view) is knight


def test_live_v13_builds_before_using_knight_to_win_from_seven_points():
    view = _view(points=7)
    city = Action("BUILD_CITY", target=0)
    knight = view.legal_actions[1]
    end = Action("END_TURN")
    own = replace(view.players[0], resource_count=5)
    incumbent = replace(view.players[1], has_largest_army=True, played_knights=3)
    view = replace(
        view,
        context=replace(view.context, has_rolled=True),
        hand=(0, 0, 0, 2, 3),
        players=(own, incumbent, *view.players[2:]),
        legal_actions=(end, city, knight),
    )
    policy = LiveV13(0, SimpleNamespace(upstream_driver=lambda _: None), None, None, None, None)
    policy.ordinary = view, end

    assert policy.propose_quote(view, history=None) is None
    assert policy.act(view) is city
    assert policy._winning_route(view) == (city, knight)

    tied = replace(incumbent, played_knights=4)
    no_award = replace(view, players=(own, tied, *view.players[2:]))
    policy.ordinary = no_award, end
    assert policy.act(no_award) is end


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
