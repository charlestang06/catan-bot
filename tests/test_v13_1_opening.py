from dataclasses import replace

from catan_bot.board import BoardSpec, Port, RulesConfig
from catan_bot.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    Road,
)
from catan_bot.settlement_sites import settlement_exclusion
from catan_bot.v13_1.opening import _Draft, choose_opening


def _view(products, ports, buildings, roads, edges):
    # Public tiles and ports from the two ranked openings, in BoardSpec order.
    board = BoardSpec.standard()
    resources = {"W": "WOOD", "B": "BRICK", "S": "SHEEP", "G": "WHEAT", "O": "ORE", "D": "DESERT"}
    coastal = ((0, 5), (6, 7), (12, 22), (16, 17), (26, 40), (35, 36), (45, 46), (48, 49), (50, 51))
    board = replace(
        board,
        tiles=tuple(
            replace(tile, resource=resources[token[0]], number=int(token[1:]))
            for tile, token in zip(board.tiles, products.split(), strict=True)
        ),
        ports=tuple(
            Port(pair) if key == "-" else Port(pair, resources[key], 2)
            for pair, key in zip(coastal, ports, strict=True)
        ),
    )
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("BUILD_INITIAL_ROAD", 0, 0, 1),
        tuple(PublicPlayer(i, 0, 0, 0) for i in range(4)),
        ZERO,
        ZERO,
        tuple(Building(*b) for b in buildings),
        tuple(Road(*r) for r in roads),
        next(tile.id for tile in board.tiles if not tile.number),
        tuple(Action("BUILD_ROAD", e) for e in edges),
    )


def _steal():
    return _view(
        "W5 S2 B6 O10 S9 O4 W3 O8 B3 B11 S5 G8 G4 G6 D0 W10 S11 W12 G9",
        "-SWB-O--G",
        [(33, 0)],
        [],
        (42, 43, 48),
    )


def _fort():
    return _view(
        "O3 W8 G10 D0 G4 S5 W9 G6 B9 S11 S6 B12 G2 W10 O3 O11 W5 S8 B4",
        "BW-O-G-S-",
        [(2, 3), (8, 2), (25, 0), (42, 1)],
        [(1, 3), (7, 2), (62, 1)],
        (31, 32, 38),
    )


def _before_placement(view):
    buildings = tuple(b for b in view.buildings if b.owner != 0)
    blocked = settlement_exclusion(view.board, buildings)
    return replace(
        view,
        buildings=buildings,
        context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 0),
        legal_actions=tuple(Action("BUILD_SETTLEMENT", v) for v in range(54) if v not in blocked),
    )


def test_steal_preserves_twelve_pips_and_aims_for_richer_expansion():
    view = _steal()
    before = _before_placement(view)
    native = Action("BUILD_SETTLEMENT", 33)
    assert choose_opening(before, native) is native
    assert choose_opening(view, view.legal_actions[2]) == Action("BUILD_ROAD", 42)


def test_fort_independent_replay_decisions_in_fourth_draft_position():
    view = _fort()
    before = _before_placement(view)
    assert choose_opening(before, Action("BUILD_SETTLEMENT", 25)) == Action("BUILD_SETTLEMENT", 29)
    # Conditional on the original settlement, the native road points at 14
    # and 16. Edge 38 instead points at a nine-pip wood/brick/sheep site.
    assert choose_opening(view, view.legal_actions[0]) == Action("BUILD_ROAD", 38)


def test_plow_risk_depends_on_rival_production_and_turn_order():
    draft = _Draft(_fort())
    production = (2, 2, 1, 1, 1)

    # Compare identical sites. A rival can reach a neighboring intersection
    # first and deny site 29 without having to build at 29.
    def value():
        return draft._frontier({30}, {29, 19}, production)

    safe = value()
    draft.threats[19] = 2
    tied = value()
    draft.threats[19] = 4
    assert value() < tied < safe


def test_redundancy_requires_distinct_sites_outside_distance_exclusion():
    draft = _Draft(_steal())
    production = (2, 2, 1, 1, 1)
    one = draft._frontier({24}, {20}, production)
    assert draft._frontier({24}, {20, 23}, production) > one
    assert draft._frontier({24, 18}, {20, 21}, production) == one


def test_setup_guard_preserves_non_setup_and_nonstandard_native_actions():
    view = _steal()
    native = view.legal_actions[-1]
    assert (
        choose_opening(replace(view, context=DecisionContext("PLAY_TURN", 0, 0, 1)), native)
        is native
    )
    rules = replace(view.rules, victory_points=12)
    assert choose_opening(replace(view, rules=rules), native) is native


def test_city_income_breaks_close_second_pick_when_expansion_is_blocked():
    native = Action("BUILD_SETTLEMENT", 25)
    alternative = Action("BUILD_SETTLEMENT", 15)
    view = replace(
        _steal(),
        context=DecisionContext("BUILD_INITIAL_SETTLEMENT", 0, 0, 7),
        legal_actions=(native, alternative),
    )
    draft = _Draft(view)
    # Both have ten pips. Isolate the two expansion forecasts to check that
    # the city premium only changes the close decision without good access.
    draft.frontier = lambda site, tips: 10
    assert draft.settlement(native) == native
    draft.frontier = lambda site, tips: 0
    assert draft.settlement(native) == alternative


def test_settlement_must_commit_one_free_road_before_future_picks():
    draft = _Draft(_before_placement(_steal()))
    current = draft.available - draft.exclusion[33]
    fragile, reliable = sorted(draft.open[33])[:2]

    def access(tips, available, production):
        if fragile in tips:
            return 10 if available == current else 0
        return 6

    draft._frontier = access
    assert draft.frontier(33, {fragile}) == 4
    assert draft.frontier(33, {reliable}) == 6
    assert draft.frontier(33, {fragile, reliable}) == 6
