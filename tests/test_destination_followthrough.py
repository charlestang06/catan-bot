from dataclasses import replace

import pytest

from colonist_rl.board import BoardSpec, Port, RulesConfig, Tile
from colonist_rl.contracts import Action, Building, DecisionContext, Observation, PublicPlayer, Road
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.destination_followthrough import DestinationFollowThrough
from colonist_rl.planner.race_to_ten import _PublicRace
from colonist_rl.planner.road_plan_value import price_expansion_sites
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites
from colonist_rl.simulator import FourPlayerGame


def paid_menu(v):
    roads = tuple(
        Action("BUILD_ROAD", e)
        for e in connectable_road_edges(v.board, v.buildings, v.roads, v.player_id)
    )
    settlements = tuple(
        Action("BUILD_SETTLEMENT", n)
        for n in connected_settlement_sites(v.board, v.buildings, v.roads, v.player_id)
        if all(card >= 1 for card in v.hand[:4])
    )
    return replace(v, legal_actions=(*roads, *settlements, Action("END_TURN")))


def action(v, kind, target=None):
    return next(a for a in v.legal_actions if a.kind == kind and a.target == target)


@pytest.fixture
def opening():
    game = FourPlayerGame(corrected_topology=True)
    game.reset(255)
    game.step(action(game.observe(), "BUILD_SETTLEMENT", 18))
    v = game.observe()
    return paid_menu(
        replace(
            v,
            roads=(Road(21, 0),),
            hand=(4, 4, 2, 2, 0),
            context=replace(v.context, kind="PLAY_TURN", has_rolled=True),
        )
    )


@pytest.fixture
def network():
    edges = ((0, 1), (1, 2), (2, 3), (3, 4), (1, 5), (5, 6))
    board = BoardSpec(
        (Tile(0, 0, 0, "WHEAT", 6), Tile(1, 1, 0, "ORE", 8)),
        tuple((v, 0) for v in range(7)),
        edges,
        ((0,), (3,)),
        ((), ()),
    )
    return paid_menu(
        Observation(
            0,
            board,
            RulesConfig.standard(),
            DecisionContext("PLAY_TURN", 0, 0, 15, has_rolled=True),
            tuple(PublicPlayer(p, 2, 12 if p == 0 else 0, 0) for p in range(4)),
            (3, 3, 1, 3, 2),
            (0,) * 5,
            (Building(0, 0),),
            (Road(0, 0),),
            -1,
            (),
        )
    )


def test_opening_connector_is_preserved_until_confirmation_and_cashes_in(opening):
    p = DestinationFollowThrough()
    p.remember(39, (51,))
    a = action(opening, "BUILD_ROAD", 20)
    assert p.choose(opening, a) is action(opening, "BUILD_ROAD", 51)
    assert p.target == 39 and p.route == (51,)
    assert p.choose(opening, a) is action(opening, "BUILD_ROAD", 51)
    fresh = paid_menu(opening)
    assert p.choose(fresh, action(fresh, "BUILD_ROAD", 20)) is action(fresh, "BUILD_ROAD", 51)
    connected = paid_menu(replace(fresh, roads=(*fresh.roads, Road(51, 0)), hand=(3, 3, 2, 2, 0)))
    assert p.choose(connected, action(connected, "END_TURN")) is action(
        connected, "BUILD_SETTLEMENT", 39
    )
    assert p.target == 39 and p.route == ()
    built = paid_menu(replace(connected, buildings=(*connected.buildings, Building(39, 0))))
    end = action(built, "END_TURN")
    assert p.choose(built, end) is end and p.target is None
    assert p.last_decision.reason == "destination_acquired"
    assert p.last_decision.previous_target == 39


def test_two_road_plan_with_no_opening_intent_is_purchased_in_order(network):
    p = DestinationFollowThrough()
    assert p.choose(network, action(network, "BUILD_ROAD", 4)) is action(network, "BUILD_ROAD", 1)
    assert (p.target, p.route) == (3, (1, 2))
    advanced = paid_menu(replace(network, hand=(2, 2, 1, 3, 2), roads=(*network.roads, Road(1, 0))))
    assert p.choose(advanced, action(advanced, "BUILD_ROAD", 4)) is action(
        advanced, "BUILD_ROAD", 2
    )
    assert p.route == (2,)
    at_site = paid_menu(
        replace(advanced, hand=(1, 1, 1, 3, 2), roads=(*advanced.roads, Road(2, 0)))
    )
    assert p.choose(at_site, action(at_site, "BUILD_SETTLEMENT", 2)) is action(
        at_site, "BUILD_SETTLEMENT", 3
    )
    assert p.last_decision.reason == "settle_destination"


def test_default_keeps_the_harbor_that_funds_another_settlement_this_turn(network):
    # 2--3--4 are all legal. Site 3 has productive ore but excludes both outer
    # sites, whereas site 2 allows an immediate 2 ore -> 1 sheep trade to settle 4.
    hand = (2, 2, 1, 2, 2)
    view = paid_menu(
        replace(
            network,
            board=replace(network.board, ports=(Port((1, 2), "ORE", 2),)),
            buildings=(*network.buildings, Building(6, 0)),
            roads=tuple(Road(e, 0) for e in range(4)),
            hand=hand,
            players=(
                replace(
                    network.players[0], resource_count=sum(hand), roads_left=11, settlements_left=3
                ),
                *network.players[1:],
            ),
        )
    )
    port = action(view, "BUILD_SETTLEMENT", 2)
    middle = action(view, "BUILD_SETTLEMENT", 3)
    prices = price_expansion_sites(view, (2, 3, 4), roads_to_pay=0)
    assert prices[3].score > max(prices[2].score, prices[4].score)

    race = _PublicRace(view)
    original = race._project_root(port)
    end, holder, steps = race._turn(original.state, original.holder, frozenset())
    assert [(s.kind, s.target) for s in steps] == [
        ("MARITIME_TRADE", None),
        ("BUILD_SETTLEMENT", 4),
    ]
    assert steps[0].give == (0, 0, 0, 0, 2) and steps[0].receive == (0, 0, 1, 0, 0)
    assert race.points(end, holder) == view.own_victory_points + 2
    other = race._project_root(middle)
    end, holder, steps = race._turn(other.state, other.holder, frozenset())
    assert not steps and race.points(end, holder) == view.own_victory_points + 1

    assert PlannerPolicy(destination_planning=False).act(view) is port
    planner = PlannerPolicy()
    planner.destination_plan.remember(3, ())
    assert planner.act(view) is port
    assert planner.destination_plan.target == 2
    assert planner.destination_plan.last_decision.reason == "preserve_same_turn_points"


def test_blocked_destination_is_replaced_and_money_actions_stay_available(network):
    p = DestinationFollowThrough()
    p.remember(3, (1, 2))
    other = Action("BUY_DEVELOPMENT_CARD")
    menu = replace(network, legal_actions=(*network.legal_actions, other))
    assert p.choose(menu, other) is other and p.target == 3
    blocked = paid_menu(replace(menu, buildings=(*menu.buildings, Building(3, 1))))
    road = p.choose(blocked, action(blocked, "BUILD_ROAD", 4))
    assert road is action(blocked, "BUILD_ROAD", 4)
    assert p.target == 5 and p.route == (4,)
    assert p.last_decision.previous_target == 3


def test_free_roads_name_destinations_using_only_remaining_paid_cost(network):
    p = DestinationFollowThrough()
    v = replace(
        network,
        legal_actions=tuple(a for a in network.legal_actions if a.kind == "BUILD_ROAD"),
        hand=(1, 1, 1, 2, 2),
        context=replace(network.context, free_roads=2, has_rolled=False),
    )
    assert p.choose(v, action(v, "BUILD_ROAD", 4)) is action(v, "BUILD_ROAD", 1)
    assert p.route == (1, 2) and p.target == 3


def test_blocked_primary_restores_second_setup_destination_and_route(network):
    p = DestinationFollowThrough()
    p.remember(3, (1, 2), alternate=(6, (4, 5)))
    watch = replace(network, buildings=(*network.buildings, Building(3, 1)))
    passed = action(watch, "END_TURN")
    assert p.choose(watch, passed) is passed
    assert (p.target, p.route, p.source) == (6, (4, 5), "opening_alternate")
    assert (p.last_decision.previous_target, p.last_decision.reason) == (3, "alternate_after_block")


def test_finishing_range_protects_roads_but_reprices_equivalent_sites(network):
    p = DestinationFollowThrough()
    p.remember(3, (1, 2))
    late = replace(
        network, players=(replace(network.players[0], victory_points=7), *network.players[1:])
    )
    road = action(late, "BUILD_ROAD", 4)
    assert p.choose(late, road) is road
    built = paid_menu(replace(late, roads=(*late.roads, Road(1, 0), Road(2, 0))))
    assert p.choose(built, action(built, "BUILD_SETTLEMENT", 2)) is action(
        built, "BUILD_SETTLEMENT", 3
    )
    winning = replace(
        built, players=(replace(built.players[0], victory_points=9), *built.players[1:])
    )
    immediate = action(winning, "BUILD_SETTLEMENT", 2)
    assert p.choose(winning, immediate) is immediate


def test_connected_unfunded_target_can_reserve_its_road_materials(opening):
    p = DestinationFollowThrough()
    p.remember(39, (51,))
    connected = paid_menu(
        replace(opening, roads=(*opening.roads, Road(51, 0)), hand=(1, 1, 0, 0, 0))
    )
    road = action(connected, "BUILD_ROAD", 20)
    assert p.choose(connected, road) is action(connected, "END_TURN")
    assert p.target == 39 and p.route == ()
    assert p.last_decision.reason == "reserve_connected_settlement"


def test_preserves_an_actual_longest_road_purchase(network):
    tail = ((4, 5), (4, 6))
    board = replace(network.board, edges=(*network.board.edges[:4], *tail))
    view = paid_menu(replace(network, board=board, roads=tuple(Road(e, 0) for e in range(4))))
    p = DestinationFollowThrough()
    p.remember(6, (5,))
    ordinary = action(view, "BUILD_ROAD", 4)
    assert p.choose(view, ordinary) is ordinary
    assert p.last_decision.reason == "preserve_road_award"


def test_preserves_settlement_that_cuts_two_rival_roads(opening):
    own = (*opening.roads, Road(51, 0), Road(20, 0))
    rival = tuple(
        Road(e, 1) for e, ends in enumerate(opening.board.edges) if 15 in ends and e != 20
    )
    assert len(rival) == 2
    menu = paid_menu(replace(opening, roads=(*own, *rival)))
    p = DestinationFollowThrough()
    p.remember(39, (51,))
    cut = action(menu, "BUILD_SETTLEMENT", 15)
    assert p.choose(menu, cut) is cut
    assert p.last_decision.reason == "preserve_settlement_cut"


def test_declines_a_purposeless_spur_but_preserves_a_trail_extension(network):
    # 0--1--2--3--4 is our four-edge highway. The remaining dead-end stub from 1
    # to 5 has no onward edge, no rival exit, no spacing-legal site, and no trail gain.
    board = replace(network.board, edges=(*network.board.edges[:4], (1, 5), (4, 6)))
    own = tuple(Road(e, 0) for e in range(4))
    buildings = (Building(0, 0), Building(2, 0), Building(5, 0), Building(6, 0))
    v = paid_menu(
        replace(network, board=board, buildings=buildings, roads=own, hand=(1, 1, 0, 0, 0))
    )
    p = DestinationFollowThrough()
    assert p.choose(v, action(v, "BUILD_ROAD", 4)) is action(v, "END_TURN")
    assert p.last_decision.reason == "decline_dead_end_road"
    through = action(v, "BUILD_ROAD", 5)
    assert p.choose(v, through) is through
    assert p.last_decision.reason == "preserve_road_award"
    forced = replace(
        v, legal_actions=(action(v, "BUILD_ROAD", 4),), context=replace(v.context, free_roads=1)
    )
    road = forced.legal_actions[0]
    assert p.choose(forced, road) is road
