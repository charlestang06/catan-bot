"""Exercise player-visible race decisions without reading simulator state."""

from dataclasses import replace

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.race_to_ten import RaceToTenPolicy


class EndParent:
    def act(self, view):
        return view.legal_actions[-1]


def race_view(hand=(1, 1, 0, 0, 0), *, points=6, actions=(), roads=(), buildings=()):
    return Observation(
        0,
        BoardSpec.from_hexes(((0, 0),)),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 1, has_rolled=True),
        (PublicPlayer(0, points, sum(hand), 0, longest_road=len(roads)),)
        + tuple(PublicPlayer(i, 7, 0, 0) for i in (1, 2, 3)),
        hand,
        (0, 0, 0, 0, 0),
        buildings,
        roads,
        0,
        (*actions, Action("END_TURN")),
    )


def test_immediate_road_award_win_counts_edge_into_opponent_blocker():
    road = Action("BUILD_ROAD", target=4)
    view = race_view(
        points=8,
        actions=(road,),
        roads=tuple(Road(i, 0) for i in range(4)),
        buildings=(Building(0, 0), Building(5, 1)),
    )
    policy = RaceToTenPolicy(EndParent())
    decision = policy.rank(view)
    assert decision.action is road
    assert decision.raw_action is view.legal_actions[-1]
    assert decision.reason == "guaranteed_win"
    assert decision.roots[0].wins == 48
    assert policy.candidates(view) == (road,)


def test_tied_road_holder_keeps_award():
    road = Action("BUILD_ROAD", target=4)
    view = race_view(
        points=8,
        actions=(road,),
        roads=tuple(Road(i, 0) for i in range(4)),
        buildings=(Building(0, 0),),
    )
    view = replace(
        view,
        players=(
            view.players[0],
            replace(view.players[1], has_longest_road=True, longest_road=5),
            *view.players[2:],
        ),
    )
    decision = RaceToTenPolicy(EndParent()).rank(view)
    assert decision.action is view.legal_actions[-1]
    assert decision.reason != "guaranteed_win"
    assert all(root.wins == 0 for root in decision.roots)


def test_capped_slate_is_deterministic_and_retains_original_objects():
    hand = (4, 4, 4, 2, 3)
    trades = tuple(
        Action(
            "MARITIME_TRADE",
            give=tuple(4 * int(j == i) for j in range(5)),
            receive=tuple(int(j == k) for j in range(5)),
        )
        for i in range(3)
        for k in range(5)
        if k != i
    )
    view = race_view(
        hand,
        actions=(Action("BUILD_CITY", target=0), *trades),
        buildings=(Building(0, 0),),
    )
    policy = RaceToTenPolicy(EndParent())
    first = policy.rank(view)
    second = policy.rank(view)
    assert first == second
    assert 2 <= len(first.roots) <= 6
    assert any(root.action is view.legal_actions[-1] for root in first.roots)
    assert all(any(root.action is legal for legal in view.legal_actions) for root in first.roots)


def test_below_six_points_defers_to_parent():
    view = race_view(points=5, actions=(Action("BUILD_ROAD", target=0),))
    decision = RaceToTenPolicy(EndParent()).rank(view)
    assert decision.action is view.legal_actions[-1]
    assert decision.roots == ()
