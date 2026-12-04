"""Road Building proofs must survive the live menu and native end-of-game scoring."""

import gzip
import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_turn_win_search import _view as public_turn

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import DEVELOPMENT_CARDS, RESOURCES, Action, Road, TradeOffer
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.immediate_turn_win import immediate_win_action
from colonist_rl.planner.road_building_finish import find_road_building_finish
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.planner.v9 import V9Policy
from colonist_rl.race_action_effects import _key
from colonist_rl.simulator import corrected_game
from tools.joint_strategy_match import ChanceTape, new_match

FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture(scope="module")
def historical_roots():
    rows = json.loads(gzip.decompress((FIXTURES / "road-building-finishes.json.gz").read_bytes()))
    expected = (
        "d294d62be405881b96e7a640139e801ac7a831e2732d29f42c2aa748af3d396c",
        "470d89518d75c060ced2195efac145a49e9905b08fd71ba5e0cd19304b212b74",
    )
    for row, signature in zip(rows, expected, strict=True):
        data = json.dumps(row["view"], sort_keys=True, separators=(",", ":")).encode()
        assert hashlib.sha256(data).hexdigest() == row["sha256"] == signature
    return [view_from_dict(row["view"]) for row in rows]


@pytest.mark.parametrize(("index", "turn", "edges"), [(0, 78, (6, 7)), (1, 81, (35, 36))])
def test_production_act_finds_both_observed_pre_roll_finishes(historical_roots, index, turn, edges):
    view = historical_roots[index]
    assert not view.context.has_rolled and view.context.turn_number == turn
    route = find_road_building_finish(view)
    assert route == (Action("PLAY_ROAD_BUILDING"), *(Action("BUILD_ROAD", target=i) for i in edges))
    assert PlannerPolicy(road_building_finish=False).act(view).kind == "ROLL"
    assert PlannerPolicy().act(view) is route[0]
    assert V9Policy().act(view) is route[0]
    retry = replace(view, legal_actions=tuple(replace(a) for a in view.legal_actions))
    assert PlannerPolicy().act(retry) is next(a for a in retry.legal_actions if a == route[0])


def test_earlier_presets_keep_their_actions_unless_explicitly_enabled(historical_roots):
    view = historical_roots[0]
    v6 = PlannerPolicy(destination_planning=False)
    assert v6.identity == "public-planner-v6" and v6.act(view).kind == "ROLL"
    opt_in = PlannerPolicy(destination_planning=False, road_building_finish=True)
    assert opt_in.identity == "public-planner-v6+road-building-finish"
    assert opt_in.act(view).kind == "PLAY_ROAD_BUILDING"


def _replay_peer_prefix(driver, tape, root):
    # Recovered with the v7-improvements reproduction guide from v7 release 8a9f10fb and the
    # original v8 policy. The full hash comes from v7-improvements/finish/result.json.
    # Current v5 peers use a later opening model and can diverge at the first settlement.
    archive = FIXTURES / "road-building-peer-history.json.gz"
    events = json.loads(gzip.decompress(archive.read_bytes()))
    trace = hashlib.sha256()
    for event in events:
        trace.update(json.dumps(event, sort_keys=True, separators=(",", ":")).encode())
    assert trace.hexdigest() == "0a3f4a3e9bcb2d922903170bf632c5226bff4c1613e71e19d8c288f82a7c40f0"

    for version, actor, payload in events:
        view = driver.view
        if view.context.version == root.context.version:
            break
        if version == "offer":
            assert actor == view.context.version
            driver.env.offer_trade(TradeOffer(**payload))
        else:
            assert (version, actor) == (view.context.version, view.player_id)
            move = Action(**payload)
            assert move in view.legal_actions
            result = tape.step(driver, view, move)
            assert not result.terminated and not result.truncated
    assert driver.view == root


@pytest.mark.gameplay
@pytest.mark.parametrize(
    ("board", "seat", "field", "turn", "edges"),
    [(917673001, 0, "hybrid", 78, (6, 30)), (917673003, 3, "peer", 81, (35, 36))],
)
def test_native_agent_executes_both_free_edges_on_the_observed_winning_turn(
    board, seat, field, turn, edges, historical_roots
):
    driver = new_match(board, seat, "heuristics" if field == "peer" else field)
    tape = ChanceTape(_key(board, 917673, seat), driver, reuse_observations=True)
    if field == "peer":
        _replay_peer_prefix(driver, tape, historical_roots[1])
    # Replay the protected pricing and acceptance rules used by the recorded games.
    policy = PlannerPolicy(learned_trades=False, exact_trades=False)
    released = V9Policy()
    winning_turn = []
    while driver.view.context.turn_number <= turn:
        driver.maybe_offer(focal_policy=policy)
        view = driver.view
        move = policy.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(move is legal for legal in view.legal_actions)
        if view.context.turn_number == turn:
            assert released.act(view) is move
            winning_turn.append(move)
        result = tape.step(driver, view, move)
        assert not result.truncated
        if result.terminated:
            break
    assert result.terminated and result.winner == seat
    if field == "peer":
        assert tuple(driver.env.observe(p).own_victory_points for p in range(4)) == (6, 4, 6, 11)
    assert winning_turn == [
        Action("PLAY_ROAD_BUILDING"),
        *(Action("BUILD_ROAD", target=i) for i in edges),
    ]


def card_game(hand, *, extra_vp=0):
    """Use a recorded native board with controlled hand and an old, playable card."""
    case = json.loads((FIXTURES / "gameplay-endgames.json").read_bytes())["city_trade_longest_road"]
    game = corrected_game()
    game.reset(case["board_seed"])
    for entry in case["recorded_actions"][: case["decision_version"]]:
        game.step(Action(**entry))
    view = game.observe()
    state = game.game.state
    player = state.player_state
    prefix = f"P{view.player_id}_"
    hands = [game._hand(p) for p in range(4)]
    for index, resource in enumerate(RESOURCES):
        state.resource_freqdeck[index] += view.hand[index] - hand[index]
        player[prefix + resource + "_IN_HAND"] = hand[index]
    game._record_known_changes(hands, "FIXTURE_HAND", view.player_id)
    state.development_listdeck.remove("ROAD_BUILDING")
    player[prefix + "ROAD_BUILDING_IN_HAND"] += 1
    player[prefix + "ROAD_BUILDING_OWNED_AT_START"] = True
    for _ in range(extra_vp):
        state.development_listdeck.remove("VICTORY_POINT")
        player[prefix + "VICTORY_POINT_IN_HAND"] += 1
        player[prefix + "ACTUAL_VICTORY_POINTS"] += 1
    game._refresh_actions()
    game.assert_resource_conservation()
    return game


@pytest.mark.parametrize("road_stock", [1, 2])
def test_active_free_menus_reprove_each_edge_then_take_the_paid_city(road_stock):
    game = card_game((0, 0, 0, 2, 3))
    seat = game.observe().player_id
    game.game.state.player_state[f"P{seat}_ROADS_AVAILABLE"] = road_stock
    game._refresh_actions()
    start = game.observe()
    proof = find_road_building_finish(start)
    expected = ["PLAY_ROAD_BUILDING"] + ["BUILD_ROAD"] * road_stock + ["BUILD_CITY"]
    assert [a.kind for a in proof] == expected
    assert search_turn_win(start).proof is None and immediate_win_action(start) is None
    # Rolling before a required paid city introduces an unknown outcome.
    before_roll = replace(
        start,
        context=replace(start.context, has_rolled=False),
        legal_actions=(Action("ROLL"), Action("PLAY_ROAD_BUILDING")),
    )
    assert find_road_building_finish(before_roll) is None
    planner = PlannerPolicy()
    for index, kind in enumerate(expected):
        view = game.observe()
        assert view.context.turn_number == start.context.turn_number
        action = planner.act(view)
        assert action.kind == kind and any(action is a for a in view.legal_actions)
        if view.context.free_roads:
            assert view.hand == start.hand
        result = game.step(action)
        assert not result.truncated and result.terminated == (index == len(expected) - 1)
    assert result.winner == seat


def test_existing_paid_win_and_paid_route_take_precedence():
    for hand, extra_points in (((0, 0, 0, 2, 3), 2), ((1, 1, 0, 2, 3), 0)):
        view = card_game(hand, extra_vp=extra_points).observe()
        existing = immediate_win_action(view) or search_turn_win(view).proof.action
        assert find_road_building_finish(view)[0] is not existing
        assert PlannerPolicy().act(view) is existing


@pytest.mark.parametrize(
    ("points", "roads", "hand", "paid"),
    [(9, (), (1, 1, 1, 1, 0), "BUILD_SETTLEMENT"), (8, (0, 1), (1, 1, 0, 0, 0), "BUILD_ROAD")],
)
def test_two_free_edges_can_unlock_an_exact_funded_settlement_or_third_road(
    points, roads, hand, paid
):
    view = public_turn(points=points)
    view = replace(
        view,
        hand=hand,
        development=tuple(int(name == "ROAD_BUILDING") for name in DEVELOPMENT_CARDS),
        players=(
            replace(view.players[0], resource_count=sum(hand), longest_road=len(roads)),
            *view.players[1:],
        ),
        roads=tuple(Road(i, view.player_id) for i in roads),
        legal_actions=(Action("PLAY_ROAD_BUILDING"), Action("END_TURN")),
    )
    proof = find_road_building_finish(view)
    assert [a.kind for a in proof] == ["PLAY_ROAD_BUILDING", "BUILD_ROAD", "BUILD_ROAD", paid]
    assert all(a.target is not None for a in proof[1:])
    empty = replace(
        view,
        hand=(0, 0, 0, 0, 0),
        players=(replace(view.players[0], resource_count=0), *view.players[1:]),
    )
    assert find_road_building_finish(empty) is None


def test_first_free_road_can_end_game_and_a_restricted_menu_is_respected():
    game = card_game((0, 0, 0, 0, 0), extra_vp=1)
    policy = PlannerPolicy()
    start = game.observe()
    proof = find_road_building_finish(start)
    assert [a.kind for a in proof] == ["PLAY_ROAD_BUILDING", "BUILD_ROAD"]
    view = game.step(policy.act(start)).observation
    assert view.context.free_roads == 2
    winning_road = policy.act(view)
    assert winning_road is immediate_win_action(view)
    restricted = replace(
        view, legal_actions=tuple(a for a in view.legal_actions if a != winning_road)
    )
    other = find_road_building_finish(restricted)
    assert other and any(other[0] is a for a in restricted.legal_actions)
    empty_stock = tuple(
        replace(p, roads_left=0) if p.player_id == view.player_id else p for p in view.players
    )
    assert find_road_building_finish(replace(view, players=empty_stock)) is None
    win = game.step(winning_road)
    assert win.terminated and not win.truncated and win.winner == start.player_id


def test_winning_card_suppresses_otherwise_sendable_offer(monkeypatch):
    from colonist_rl.planner import priced_trade

    view = card_game((0, 0, 0, 2, 3)).observe()
    public_vp = next(p.victory_points for p in view.players if p.player_id == view.player_id)
    partner = next(
        p for p in view.players if p.player_id != view.player_id and p.victory_points <= public_vp
    )
    offer = TradeOffer(
        "candidate", view.player_id, partner.player_id, (0, 0, 0, 1, 0), (0, 0, 1, 0, 0)
    )
    monkeypatch.setattr(priced_trade, "propose_priced_trade", lambda _, **kwargs: offer)
    v7 = PlannerPolicy(road_building_finish=False)
    assert v7.identity == "public-planner-v7" and v7.propose(view) is offer
    assert PlannerPolicy().propose(view) is None
    spent = replace(view, context=replace(view.context, has_played_development_card=True))
    assert PlannerPolicy().propose(spent) is offer


def test_ineligible_inputs_and_absent_card_use_existing_policy(historical_roots):
    view = historical_roots[0]
    for changed in (
        replace(view, legal_actions=(Action("ROLL"),)),
        replace(view, context=replace(view.context, actor=(view.player_id + 1) % 4)),
        replace(view, context=replace(view.context, has_played_development_card=True)),
        replace(view, development=()),
        replace(view, context=replace(view.context, free_roads=1), development=()),
        replace(view, player_id=9),
    ):
        assert find_road_building_finish(changed) is None
    no_card = replace(view, legal_actions=(Action("ROLL"),))
    assert PlannerPolicy().act(no_card) is PlannerPolicy(road_building_finish=False).act(no_card)
