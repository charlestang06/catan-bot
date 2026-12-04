from dataclasses import replace

import pytest
from test_immediate_turn_win import _view as knight_view
from test_monopoly_policy import _mono, _position
from test_turn_win_search import _view as finish_view

from colonist_rl.board import BoardSpec
from colonist_rl.contracts import ZERO, Action, Building, ResourceBelief, Road
from colonist_rl.planner.public_turn_planner import PublicTurnPlannerPolicy
from tools.joint_strategy_match import new_match, play_setup


def test_funding_follows_a_city_route_using_each_fresh_legal_menu(monkeypatch):
    from colonist_rl.planner.policy import PlannerPolicy, _PlannerEconomy

    # Hold the incumbent at END_TURN to isolate the deployed funding layer.
    monkeypatch.setattr(_PlannerEconomy, "act", lambda _, view: view.legal_actions[-1])
    view = finish_view(points=4, bank=(6, 6, 6, 6, 7))
    trade, end = view.legal_actions
    planner = PlannerPolicy()
    assert PlannerPolicy(funding=False).act(view) is end
    assert planner.act(view) is trade

    fresh_trade = replace(trade)
    second = replace(
        view,
        context=replace(view.context, version=2),
        hand=(0, 0, 2, 1, 3),
        bank=(6, 6, 8, 5, 7),
        players=(replace(view.players[0], resource_count=6), *view.players[1:]),
        legal_actions=(fresh_trade, end),
    )
    assert planner.act(second) is fresh_trade
    city = Action("BUILD_CITY", target=0)
    third = replace(
        second,
        context=replace(view.context, version=3),
        hand=(0, 0, 0, 2, 3),
        bank=(6, 6, 10, 4, 7),
        players=(replace(view.players[0], resource_count=5), *view.players[1:]),
        legal_actions=(city, end),
    )
    assert planner.act(third) is city


def test_funding_presets_and_variant_rules(monkeypatch):
    from colonist_rl.planner.policy import PlannerPolicy, _PlannerEconomy

    monkeypatch.setattr(_PlannerEconomy, "act", lambda _, view: view.legal_actions[-1])
    view = finish_view(points=4, bank=(6, 6, 6, 6, 7))
    for kwargs, expected in (
        ({"funding": False}, "public-planner-v5"),
        ({"draft_opening": False}, "public-planner-v4"),
        ({"selective_robber": False}, "public-planner-v3"),
        ({"selective_robber": False, "draft_opening": True}, "public-planner-v3+draft-save"),
    ):
        policy = PlannerPolicy(**kwargs)
        assert policy.identity == expected
        assert policy.act(view) is view.legal_actions[-1]

    planner = PlannerPolicy()
    assert planner.identity == PlannerPolicy.identity == "public-planner-v8+fourth-seat-road-grant"
    prior = PlannerPolicy(destination_planning=False)
    assert prior.identity == "public-planner-v6"
    assert prior.destination_plan is None
    assert prior.act(view) is view.legal_actions[0]
    assert planner.act(view) is view.legal_actions[0]
    variant = replace(view, rules=replace(view.rules, victory_points=12))
    assert planner.act(variant) is variant.legal_actions[-1]


def test_default_names_the_exact_opening_route_and_returns_fresh_menu_actions():
    from colonist_rl.planner import PlannerPolicy
    from colonist_rl.simulator import FourPlayerGame

    game = FourPlayerGame(corrected_topology=True)
    game.reset(255)
    game.step(next(a for a in game.observe().legal_actions if a.target == 18))
    view = game.observe()
    prior, default = PlannerPolicy(destination_planning=False), PlannerPolicy()
    assert prior.act(view).target == 22
    road = default.act(view)
    assert road is next(a for a in view.legal_actions if a.target == 21)
    assert (default.destination_plan.target, default.destination_plan.route) == (39, (51,))

    retry = replace(view, legal_actions=tuple(replace(a) for a in view.legal_actions))
    assert default.act(retry) is next(a for a in retry.legal_actions if a.target == 21)
    assert (default.destination_plan.target, default.destination_plan.route) == (39, (51,))


def test_previous_opening_remains_selectable_on_live_setup():
    from colonist_rl.planner import PlannerPolicy

    driver = new_match(169198001, 0, "mixed")
    planner = PlannerPolicy(draft_opening=False)
    assert planner.identity == "public-planner-v4"

    def choose(view, _incumbent):
        action = planner.act(view)
        assert any(action is option for option in view.legal_actions)
        return action

    _, setup = play_setup(driver, choose)
    focal = [entry for entry in setup if entry["actor"] == 0]
    assert [entry["action"]["target"] for entry in focal] == [15, 20, 43, 58]
    assert all(entry["action"] == entry["incumbent"] for entry in focal[1::2])


@pytest.mark.parametrize(
    ("board", "seat", "expected"),
    [
        (712240003, 1, [16, 25, 13, 15]),  # changed first settlement
        (712240004, 2, [15, 17, 12, 13]),  # changed only the second road
        (712240061, 3, [10, 12, 14, 16]),  # changed second settlement
    ],
)
def test_v6_opening_reproduces_archived_planner_peer_drafts(board, seat, expected):
    from colonist_rl.planner import PlannerPolicy

    driver = new_match(board, seat, "heuristics")
    driver.policies = {p: PlannerPolicy(draft_opening=False) for p in driver.policies}
    planner = PlannerPolicy(destination_planning=False)
    _, setup = play_setup(driver, lambda view, _: planner.act(view))
    assert [entry["action"]["target"] for entry in setup if entry["actor"] == seat] == expected


def test_default_saves_a_near_funded_city_only_in_the_early_window(monkeypatch):
    from colonist_rl.planner import PlannerPolicy

    buy, end = Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN")
    view = _position((0, 0, 1, 2, 2), (ZERO, ZERO, ZERO))
    view = replace(view, legal_actions=(buy, end))
    planner = PlannerPolicy()
    monkeypatch.setattr(planner._finisher, "act", lambda _: buy)
    for turn in range(1, 6):
        position = replace(view, context=replace(view.context, turn_number=turn))
        assert planner.act(position) is end
        assert planner.act(position) is end  # two decisions on the same turn
    assert planner.act(replace(view, context=replace(view.context, turn_number=6))) is buy

    next_game = PlannerPolicy()
    monkeypatch.setattr(next_game._finisher, "act", lambda _: buy)
    assert next_game.act(view) is end
    city, rival = view.buildings
    assert next_game.act(replace(view, buildings=(replace(city, level=2), rival))) is buy


def test_planner_claims_winning_largest_army_before_rolling():
    from colonist_rl.planner import PlannerPolicy

    view = knight_view()
    assert PlannerPolicy().act(view) is view.legal_actions[1]
    assert PlannerPolicy(unblock_before_roll=False).act(view) is view.legal_actions[1]


def test_planner_default_can_steal_the_card_that_funds_a_city(monkeypatch):
    from colonist_rl.planner import PlannerPolicy

    board = BoardSpec.from_hexes(((0, 0), (2, 0)), ("WOOD", "DESERT"), (6, 0))
    baseline, ore_victim = (
        Action("MOVE_ROBBER", target=0, partner=1),
        Action("MOVE_ROBBER", target=0, partner=2),
    )
    source = knight_view(points=4)
    view = replace(
        source,
        board=board,
        context=replace(source.context, kind="MOVE_ROBBER", has_rolled=True),
        hand=(0, 0, 0, 2, 2),
        players=tuple(
            replace(p, resource_count=4 if p.player_id == 0 else 1) for p in source.players
        ),
        buildings=(
            Building(board.tile_vertices[1][0], 0),
            Building(board.tile_vertices[0][0], 1),
            Building(board.tile_vertices[0][3], 2),
        ),
        robber_tile=1,
        legal_actions=(baseline, ore_victim),
        beliefs=tuple(
            ResourceBelief(seat, cards, cards, cards, ZERO, exact=True)
            for seat, cards in (
                (1, (1, 0, 0, 0, 0)),
                (2, (0, 0, 0, 0, 1)),
            )
        ),
    )
    planner, legacy = PlannerPolicy(), PlannerPolicy(selective_robber=False)
    for policy in (planner, legacy):
        monkeypatch.setattr(policy._finisher, "act", lambda _view: baseline)

    assert planner.act(view) is ore_victim
    assert legacy.act(view) is baseline


@pytest.mark.parametrize(
    ("owner", "robber_tile", "has_legal_knight", "play_knight"),
    (
        (0, 0, True, True),
        (1, 0, True, False),
        (0, 1, True, False),
        (0, 0, False, False),
    ),
)
def test_planner_unblocks_own_production_before_rolling(
    owner, robber_tile, has_legal_knight, play_knight
):
    from colonist_rl.planner import PlannerPolicy

    board = BoardSpec.from_hexes(((0, 0), (2, 0)), ("ORE", "DESERT"), (6, 0))
    roll, knight = Action("ROLL"), Action("PLAY_KNIGHT_CARD")
    view = replace(
        knight_view(points=7),
        board=board,
        buildings=(Building(board.tile_vertices[robber_tile][0], owner),),
        robber_tile=robber_tile,
        legal_actions=(roll, knight) if has_legal_knight else (roll,),
    )

    assert PlannerPolicy().act(view) is (knight if play_knight else roll)
    assert PlannerPolicy(unblock_before_roll=False).act(view) is roll


@pytest.mark.parametrize("has_monopoly", (False, True))
def test_planner_takes_the_trade_that_certifies_a_road_win(has_monopoly):
    from colonist_rl.planner import PlannerPolicy

    view = finish_view(points=8, bank=(8, 8, 8, 8, 8))
    trade = Action("MARITIME_TRADE", give=(0, 0, 0, 4, 0), receive=(0, 1, 0, 0, 0))
    buy = Action("BUY_DEVELOPMENT_CARD")
    monopoly = Action("PLAY_MONOPOLY", resource="WHEAT")
    development_actions = (monopoly,) if has_monopoly else ()
    end = Action("END_TURN")
    view = replace(
        view,
        hand=(1, 0, 1, 4, 1),
        development=(0, 0, int(has_monopoly), 0, 0),
        players=(
            replace(view.players[0], resource_count=7, longest_road=4, roads_left=11),
            *(replace(player, resource_count=16) for player in view.players[1:]),
        ),
        roads=tuple(Road(edge, 0) for edge in range(4)),
        legal_actions=(trade, buy, *development_actions, end),
    )
    planner = PlannerPolicy()
    assert PublicTurnPlannerPolicy().act(view) is (
        monopoly if has_monopoly else buy
    )
    assert planner.act(view) is trade

    road = Action("BUILD_ROAD", target=4)
    after = replace(
        view,
        context=replace(view.context, version=2),
        hand=(1, 1, 1, 0, 1),
        bank=(8, 7, 8, 12, 8),
        players=(replace(view.players[0], resource_count=4), *view.players[1:]),
        legal_actions=(road, *development_actions, end),
    )
    assert planner.act(after) is road


def test_planner_monopoly_picks_the_build_resource_over_the_largest_haul():
    from colonist_rl.planner import PlannerPolicy

    view = _position((0, 1, 0, 4, 0), ((0, 0, 0, 7, 4), ZERO, ZERO))
    assert PlannerPolicy().act(view) is _mono(view, "ORE")
    assert PublicTurnPlannerPolicy().act(view) is _mono(view, "WHEAT")


def test_planner_holds_an_early_low_value_monopoly_and_chooses_a_legal_road():
    from colonist_rl.planner import PlannerPolicy

    view = _position((1, 1, 0, 0, 0), ((1, 0, 0, 0, 0), ZERO, ZERO))
    road = Action("BUILD_ROAD", target=0)
    view = replace(view, legal_actions=(road, *view.legal_actions))
    assert PlannerPolicy().act(view) is road


def test_planner_building_ceiling_accounts_for_known_vp_and_setup():
    from test_public_turn_planner_diagnostics import _view

    from colonist_rl.contracts import DEVELOPMENT_CARDS
    from colonist_rl.planner import PlannerPolicy

    end = Action("END_TURN")
    view = _view(ZERO, (end,))
    # A path leaves seven candidate vertices beyond the starting settlement
    # and its neighbor, of which at most four can host additional buildings.
    board = BoardSpec((), tuple((i, 0) for i in range(9)),
                      tuple((i, i + 1) for i in range(8)), (), ())
    view = replace(view, board=board)
    planner = PlannerPolicy()
    proof = planner.building_point_ceiling(view)
    assert proof is not None
    assert (proof.buildings, proof.with_known, proof.needs_another_source) == (9, 9, True)

    development = tuple(int(kind == "VICTORY_POINT") for kind in DEVELOPMENT_CARDS)
    proof = planner.building_point_ceiling(replace(view, development=development))
    assert proof is not None
    assert (proof.buildings, proof.with_known, proof.needs_another_source) == (9, 10, False)

    setup = replace(view, context=replace(view.context, kind="BUILD_INITIAL_ROAD"))
    assert planner.building_point_ceiling(setup) is None
    assert planner.act(view) is end
