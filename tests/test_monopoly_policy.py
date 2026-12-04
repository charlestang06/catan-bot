from dataclasses import replace

import pytest

from colonist_rl.board import Port
from colonist_rl.contracts import RESOURCES, ZERO, Action, Building, ResourceBelief, VisibleEvent
from colonist_rl.joint_strategy import GuardedStrategy
from colonist_rl.multi_plan_policy import MultiPlanPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.monopoly_policy import _development_points
from colonist_rl.simulator import corrected_game


def _position(hand, rival_hands, *, points=(4, 4, 4, 4), port=None):
    base = corrected_game().reset(seed=7)
    seats = tuple((base.player_id + i) % 4 for i in range(4))
    holdings = dict(zip(seats, (hand, *rival_hands), strict=True))
    scores = dict(zip(seats, points, strict=True))
    own_vertex = base.board.edges[0][0]
    other_vertex = next(
        v
        for v in reversed(range(len(base.board.vertices)))
        if v != own_vertex and not any({own_vertex, v} == set(edge) for edge in base.board.edges)
    )
    return replace(
        base,
        board=replace(
            base.board,
            tiles=tuple(replace(tile, number=0) for tile in base.board.tiles),
            ports=(Port(base.board.edges[0], port, 2),) if port else (),
        ),
        context=replace(base.context, kind="PLAY_TURN", has_rolled=True),
        hand=hand,
        buildings=(Building(own_vertex, seats[0]), Building(other_vertex, seats[1])),
        players=tuple(
            replace(
                p, victory_points=scores[p.player_id], resource_count=sum(holdings[p.player_id])
            )
            for p in base.players
        ),
        beliefs=tuple(
            ResourceBelief(seat, cards, cards, cards, ZERO, exact=True)
            for seat, cards in holdings.items()
        ),
        legal_actions=(
            *(Action("PLAY_MONOPOLY", resource=resource) for resource in RESOURCES),
            Action("END_TURN"),
        ),
    )


def _mono(view, resource):
    return next(
        a for a in view.legal_actions if a.kind == "PLAY_MONOPOLY" and a.resource == resource
    )


@pytest.mark.parametrize(
    "hand, rival_hand, port, resource",
    [
        ((0, 1, 0, 4, 0), (0, 0, 0, 7, 4), None, "ORE"),
        ((0, 0, 0, 2, 1), (6, 0, 0, 4, 0), "WHEAT", "WHEAT"),
    ],
)
def test_monopoly_prefers_a_city_to_more_cards(hand, rival_hand, port, resource):
    view = _position(hand, (rival_hand, ZERO, ZERO), port=port)
    assert GuardedStrategy("raw").act(view) is _mono(view, resource)
    assert MultiPlanPolicy(factories=(lambda _: lambda _v, _p, score: score,)).act(view) is _mono(
        view, resource
    )


def test_holds_a_low_value_monopoly_early():
    view = _position(ZERO, ((1, 0, 0, 0, 0), ZERO, ZERO))
    assert GuardedStrategy("raw").act(view) is view.legal_actions[-1]


def test_holding_still_uses_ordinary_legal_actions():
    view = _position((1, 1, 0, 0, 0), ((1, 0, 0, 0, 0), ZERO, ZERO))
    road = Action("BUILD_ROAD", target=0)
    view = replace(view, legal_actions=(road, *view.legal_actions))
    assert GuardedStrategy("raw").act(view) is road


def test_previous_policy_is_available_for_matched_comparisons():
    view = _position(ZERO, ((1, 0, 0, 0, 0), ZERO, ZERO))
    assert GuardedStrategy("raw", monopoly=False).act(view) is _mono(view, "WOOD")


def test_keeps_the_most_cards_fallback_when_a_late_opponent_is_near_ten():
    view = _position(ZERO, ((1, 0, 0, 0, 0), ZERO, ZERO), points=(4, 4, 8, 4))
    assert GuardedStrategy("raw").act(view) is _mono(view, "WOOD")


def test_monopoly_can_deny_a_win_to_a_rival_behind_the_visible_leader():
    view = _position(ZERO, ((0, 0, 0, 2, 3), (0, 0, 7, 0, 0), ZERO), points=(4, 6, 8, 4))
    contender = (view.player_id + 1) % 4
    view = replace(
        view,
        players=tuple(
            replace(p, development_count=2, played_knights=2) if p.player_id == contender else p
            for p in view.players
        ),
    )
    # The six-point rival can combine Largest Army, a city and a hidden VP.
    assert GuardedStrategy("raw").act(view) is _mono(view, "ORE")


def test_existing_immediate_win_takes_priority_over_monopoly():
    view = _position((0, 0, 0, 2, 3), (ZERO, ZERO, ZERO), points=(9, 4, 4, 4))
    win = Action("BUILD_CITY", target=view.buildings[0].vertex)
    view = replace(view, legal_actions=(win, *view.legal_actions))
    assert GuardedStrategy("raw").act(view) is win
    assert PlannerPolicy().act(view) is win


def test_timing_prices_one_hidden_card_as_either_a_vp_or_a_possible_army_knight():
    view = _position(ZERO, (ZERO, ZERO, ZERO))
    rival = replace(view.players[(view.player_id + 1) % 4], played_knights=2, development_count=1)
    view = replace(
        view,
        events=(
            VisibleEvent(1, "END_TURN", view.player_id),
            VisibleEvent(2, "END_TURN", rival.player_id),
        ),
    )
    baseline = _development_points(view, rival, (1, 1, 0))
    timed = _development_points(view, rival, (1, 1, 0), holding_time=True)
    assert baseline == {1: 0.5, 2: 0.5}
    assert set(timed) == {1, 2}
    assert timed[1] > baseline[1] and timed[2] < baseline[2]
    assert sum(timed.values()) == pytest.approx(1.0)
