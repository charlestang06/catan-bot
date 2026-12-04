from dataclasses import replace
from types import SimpleNamespace

import pytest

from colonist_rl.board import BoardSpec, Port, RulesConfig, Tile
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
    Road,
)
from colonist_rl.planner.destination_followthrough import DestinationFollowThrough
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.planner.rival_destination import RivalDestinationPlanner, _project_view


def belief(seat, hand):
    return ResourceBelief(seat, tuple(map(float, hand)), hand, hand, (0.0,) * 5, True)


@pytest.fixture
def junction():
    # Our safe site 2 is connected. Edge 3 connects us to port 4, which the next
    # player can already settle from road 4. Both sites can coexist.
    edges = ((0, 1), (1, 2), (0, 3), (3, 4), (4, 5), (5, 6))
    board = BoardSpec(
        (
            Tile(0, 0, 0, "WOOD", 3),
            Tile(1, 1, 0, "WHEAT", 8),
            Tile(2, 0, 1, "ORE", 6),
            Tile(3, 1, 1, "DESERT", 0),
        ),
        tuple((i, 0) for i in range(7)),
        edges,
        ((0, 2), (0, 4), (4, 6), ()),
        ((), (), (), ()),
        (Port((4, 5), None, 3),),
    )
    hands = ((2, 2, 1, 1, 0), (1, 1, 1, 1, 0), ZERO, ZERO)
    view = Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 100, turn_number=25, has_rolled=True),
        tuple(
            PublicPlayer(
                seat,
                3 if seat in (0, 1) else 2,
                sum(hand),
                0,
                roads_left=(12, 13, 15, 15)[seat],
                longest_road=(3, 2, 0, 0)[seat],
                settlements_left=(4, 4, 5, 5)[seat],
            )
            for seat, hand in enumerate(hands)
        ),
        hands[0],
        ZERO,
        (Building(0, 0), Building(6, 1)),
        (Road(0, 0), Road(1, 0), Road(2, 0), Road(4, 1), Road(5, 1)),
        3,
        (Action("BUILD_SETTLEMENT", 2), Action("BUILD_ROAD", 3), Action("END_TURN")),
        tuple(belief(s, h) for s, h in enumerate(hands)),
        bank=tuple(19 - sum(h[i] for h in hands) for i in range(5)),
    )
    tracker = DestinationFollowThrough()
    tracker.remember(2, ())
    planner = SimpleNamespace(
        destination_plan=tracker,
        _economy=SimpleNamespace(committed_action=None),
        _finisher=SimpleNamespace(certified_action=None),
    )
    return view, planner


def test_funded_port_road_compares_both_sites_and_follows_through(junction):
    view, planner = junction
    policy = RivalDestinationPlanner()
    stock, road, _ = view.legal_actions
    assert policy.choose(view, stock, planner) is road
    assert policy.last_decision.stock_site == 2
    assert policy.last_decision.site == 4
    assert policy.last_decision.stock_exposure > 0.5
    assert (planner.destination_plan.target, planner.destination_plan.route) == (4, (3,))
    assert policy.choose(view, stock, planner) is road
    race = _PublicRace(view)
    root = race._project_root(road)
    after = _project_view(race, root.state, root.holder)
    purchase = Action("BUILD_SETTLEMENT", 4)
    menu = replace(
        after, context=replace(view.context, version=101), legal_actions=(stock, purchase)
    )
    assert policy.choose(menu, stock, planner) is purchase
    assert planner.destination_plan.route == ()
    assert policy.last_decision.reason == "complete_funded_settlement"


def test_changed_hand_or_block_invalidates_same_turn_promise(junction):
    view, planner = junction
    policy = RivalDestinationPlanner()
    stock, road, end = view.legal_actions
    assert policy.choose(view, stock, planner) is road
    race = _PublicRace(view)
    root = race._project_root(road)
    after = _project_view(race, root.state, root.holder)
    # A real exchange changes the observed hand before the continuation is sent.
    changed = replace(
        after,
        context=replace(view.context, version=104),
        hand=(0, 1, 1, 1, 1),
        legal_actions=(end,),
        buildings=(*after.buildings, Building(4, 1)),
    )
    assert policy.choose(changed, end, planner) is end
    assert policy.last_decision is None and 4 not in policy.watched_sites


def test_funded_stock_and_certificate_have_priority(junction):
    view, planner = junction
    stock = view.legal_actions[0]
    planner._finisher.certified_action = stock
    policy = RivalDestinationPlanner()
    assert policy.choose(view, stock, planner) is stock
    planner._finisher.certified_action = None
    planner._economy.committed_action = stock
    assert (
        policy.choose(replace(view, context=replace(view.context, version=101)), stock, planner)
        is stock
    )
    assert planner.destination_plan.target == 2


def test_fresh_trade_resources_reprice_a_previously_safe_spend(junction):
    view, planner = junction
    policy = RivalDestinationPlanner()
    stock, road, _ = view.legal_actions
    rival = ZERO
    before = replace(
        view,
        bank=None,
        players=(view.players[0], replace(view.players[1], resource_count=0), *view.players[2:]),
        beliefs=(view.beliefs[0], belief(1, rival), *view.beliefs[2:]),
    )
    assert policy.choose(before, stock, planner) is stock
    assert (
        policy.choose(replace(view, context=replace(view.context, version=101)), stock, planner)
        is road
    )


def test_unfunded_paid_road_can_turn_away_from_a_rivals_payable_site(junction):
    view, planner = junction
    stock, safe, end = Action("BUILD_ROAD", 3), Action("BUILD_ROAD", 1), Action("END_TURN")
    hand = (1, 1, 1, 1, 0)
    view = replace(
        view,
        hand=hand,
        bank=None,
        roads=tuple(r for r in view.roads if r.edge != 1),
        players=(
            replace(view.players[0], roads_left=13, longest_road=2, resource_count=sum(hand)),
            *view.players[1:],
        ),
        beliefs=(belief(0, hand), *view.beliefs[1:]),
        legal_actions=(stock, safe, end),
    )
    planner.destination_plan.remember(4, (3,))
    policy = RivalDestinationPlanner()
    assert policy.choose(view, stock, planner) is safe
    assert policy.last_decision.alternate_exposure > 0.5
    assert planner.destination_plan.target == 2


def test_payable_port_after_stock_settlement_keeps_stock_order(junction):
    view, planner = junction
    stock = view.legal_actions[0]
    hand = (3, 3, 2, 2, 0)
    view = replace(
        view,
        hand=hand,
        bank=None,
        players=(replace(view.players[0], resource_count=sum(hand)), *view.players[1:]),
        beliefs=(belief(0, hand), *view.beliefs[1:]),
    )
    policy = RivalDestinationPlanner()
    assert policy.choose(view, stock, planner) is stock
    assert policy.last_decision is None


def test_rival_settlement_cut_refreshes_the_connector_even_before_a_purchase(junction):
    view, planner = junction
    tracker = planner.destination_plan
    # Starting roads 0--1--2 support route 2--3--4. A rival settlement at 2
    # cuts that connection; the independent path 0--5--6--4 still reaches 4.
    new_board = replace(
        view.board,
        vertices=tuple((i, 0) for i in range(8)),
        edges=((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 4), (2, 7)),
        ports=(),
    )
    roll = Action("ROLL")
    before = replace(
        view,
        board=new_board,
        buildings=(Building(0, 0),),
        roads=(Road(0, 0), Road(1, 0), Road(7, 1)),
        context=replace(view.context, has_rolled=False),
        legal_actions=(roll,),
    )
    tracker.remember(4, (2, 3))
    controller = RivalDestinationPlanner()
    assert controller.choose(before, roll, planner) is roll
    assert (tracker.target, tracker.route) == (4, (2, 3))
    after = replace(
        before,
        context=replace(before.context, version=110),
        buildings=(*before.buildings, Building(2, 1)),
    )
    assert controller.choose(after, roll, planner) is roll
    assert (tracker.target, tracker.route) == (4, (4, 5, 6))
