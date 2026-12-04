"""Spending choices on Orange's public board from the human-trained Practice replay."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.jsettlers import _belief, _ClassicBoard
from colonist_rl.board import RulesConfig
from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.opening_portfolios import _longest_trail, _port_ratios
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites

FIXTURE = json.loads((Path(__file__).parent / "fixtures/orange-practice-builds.json").read_text())
BOARD = _ClassicBoard(FIXTURE["tiles"], FIXTURE["ports"])
NATIVE_NODE = {v: native for native, v in BOARD.nodes.items()}
NATIVE_EDGE = {e: native for native, e in BOARD.edges.items()}


def paid_menu(view):
    player = view.players[view.player_id]
    sites = connected_settlement_sites(view.board, view.buildings, view.roads, view.player_id)
    edges = connectable_road_edges(view.board, view.buildings, view.roads, view.player_id)
    cities = [b.vertex for b in view.buildings if b.owner == view.player_id and b.level == 1]
    menu = [Action("END_TURN")]
    for kind, stock, targets in (
        ("BUILD_ROAD", player.roads_left, sorted(edges, key=NATIVE_EDGE.get)),
        ("BUILD_SETTLEMENT", player.settlements_left, sorted(sites, key=NATIVE_NODE.get)),
        ("BUILD_CITY", player.cities_left, sorted(cities, key=NATIVE_NODE.get)),
        ("BUY_DEVELOPMENT_CARD", 1, (None,)),
    ):
        if stock and all(h >= c for h, c in zip(view.hand, PUBLIC_BUILD_COSTS[kind], strict=True)):
            menu.extend(Action(kind, target=t) for t in targets)
    for donor, ratio in enumerate(_port_ratios(view, view.player_id)):
        if view.hand[donor] >= ratio:
            for recipient in range(5):
                if recipient != donor:
                    give = tuple(ratio if i == donor else 0 for i in range(5))
                    receive = tuple(int(i == recipient) for i in range(5))
                    menu.append(Action("MARITIME_TRADE", give=give, receive=receive))
    return tuple(menu)


def orange_position(name, hand):
    # The replay logs every piece and award. Hands and the bank are scenarios:
    # adversaries are assigned four unknown cards each and bank trades can clear.
    # Orange bought/played no more dev cards after turn 37 and showed one VP at finish.
    state = FIXTURE["positions"][name]
    orange = FIXTURE["seat"]
    seat = {native: (native - orange) % 4 for native in range(4)}
    players = tuple(
        PublicPlayer(
            seat[pn], resource_count=sum(hand) if pn == orange else 4, **state["players"][pn]
        )
        for pn in sorted(seat, key=seat.get)
    )
    view = Observation(
        player_id=0,
        board=BOARD.spec,
        rules=RulesConfig.standard(),
        context=DecisionContext(
            "PLAY_TURN",
            0,
            0,
            state["through_line"],
            state["turn"],
            True,
            eligible_partners=(1, 2, 3),
        ),
        players=players,
        hand=hand,
        development=(0, 0, 0, 0, 1),
        buildings=tuple(
            Building(BOARD.nodes[v], seat[p], level) for v, p, level in state["buildings"]
        ),
        roads=tuple(Road(BOARD.edges[e], seat[p]) for e, p in state["roads"]),
        robber_tile=BOARD.tiles[state["robber"]],
        legal_actions=(),
        beliefs=tuple(
            _belief(p.player_id, ZERO if p.player_id else hand, p.resource_count) for p in players
        ),
    )
    return replace(view, legal_actions=paid_menu(view))


def road_length(view, edge):
    existing = tuple(view.board.edges[r.edge] for r in view.roads if r.owner == view.player_id)
    opponents = frozenset(b.vertex for b in view.buildings if b.owner != view.player_id)
    return _longest_trail((*existing, view.board.edges[edge]), opponents)


def test_orange_can_claim_longest_road_with_all_five_settlements_placed():
    view = orange_position("before_award", (1, 1, 0, 0, 0))
    assert view.players[0].settlements_left == 0
    assert view.players[0].longest_road == 4
    assert road_length(view, BOARD.edges[0x66]) == 5
    pick = HumanTournamentPolicy().act(view)
    assert pick.kind == "BUILD_ROAD" and road_length(view, pick.target) >= 5


def test_orange_funds_a_city_instead_of_the_two_turn_53_roads():
    # Lower bound immediately after the bank trade on line 368. The next two roads,
    # two exchanges for ore, and city establish that Orange had at least these cards.
    hand = (2, 3, 3, 2, 1)
    policy = HumanTournamentPolicy()
    for _ in range(2):
        view = orange_position("before_roads", hand)
        assert view.players[0].settlements_left == 0
        assert not any(a.kind == "BUILD_SETTLEMENT" for a in view.legal_actions)
        pick = policy.act(view)
        assert pick.kind == "MARITIME_TRADE" and pick.receive == (0, 0, 0, 0, 1)
        assert pick.give in ((0, 2, 0, 0, 0), (0, 0, 2, 0, 0))
        hand = tuple(h - g + r for h, g, r in zip(hand, pick.give, pick.receive, strict=True))
    assert policy.act(orange_position("before_roads", hand)).kind == "BUILD_CITY"


def test_orange_can_settle_and_win_as_soon_as_the_city_returns_a_piece():
    view = orange_position("after_city", (1, 1, 1, 1, 0))
    assert view.players[0].settlements_left == 1
    assert view.own_victory_points == 9
    sites = {a.target for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT"}
    assert sites == {BOARD.nodes[0x67], BOARD.nodes[0x76]}
    pick = HumanTournamentPolicy().act(view)
    assert pick.kind == "BUILD_SETTLEMENT" and pick.target in sites


def test_orange_spends_a_road_on_a_threatened_title_only_if_it_helps():
    # Orange offered two wood, then paid for a road. The recorded edge 0x86
    # stopped at an enemy city. Edge 0x68 connected the two orange networks.
    view = orange_position("before_dead_end", (2, 1, 0, 0, 0))
    assert view.players[0].has_longest_road
    assert max(p.longest_road for p in view.players[1:]) == 5
    assert road_length(view, BOARD.edges[0x86]) == view.players[0].longest_road == 6
    assert road_length(view, BOARD.edges[0x68]) == 9
    pick = HumanTournamentPolicy().act(view)
    assert pick.kind == "BUILD_ROAD" and road_length(view, pick.target) == 9


@pytest.mark.parametrize(("donor", "missing"), [(0, 3), (0, 1), (2, 0)])
def test_orange_saves_until_a_4_to_1_can_fund_a_settlement(donor, missing):
    # Counterfactual on Orange's board after its city. Remove the ports and held
    # VP to exercise ordinary spending. One donor card must still be left to settle.
    def no_port_position(hand):
        view = orange_position("after_city", hand)
        view = replace(
            view,
            board=replace(view.board, ports=()),
            development=ZERO,
            players=(replace(view.players[0], development_count=0), *view.players[1:]),
        )
        return replace(view, legal_actions=paid_menu(view))

    policy = HumanTournamentPolicy()
    cards = [1, 1, 1, 1, 0]
    cards[donor], cards[missing] = 4, 0
    waiting = no_port_position(tuple(cards))
    trade = Action(
        "MARITIME_TRADE",
        give=tuple(4 if i == donor else 0 for i in range(5)),
        receive=tuple(int(i == missing) for i in range(5)),
    )
    assert trade in waiting.legal_actions
    if missing == 3:
        assert any(a.kind == "BUILD_ROAD" for a in waiting.legal_actions)
    assert policy.act(waiting).kind == "END_TURN"

    cards[donor] += 1
    funded = no_port_position(tuple(cards))
    assert policy.act(funded) == trade
    after_trade = no_port_position((1, 1, 1, 1, 0))
    pick = policy.act(after_trade)
    assert pick.kind == "BUILD_SETTLEMENT" and pick.target in {BOARD.nodes[0x67], BOARD.nodes[0x76]}
