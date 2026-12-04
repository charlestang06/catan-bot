from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.board import BoardSpec, Port, RulesConfig
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    VisibleEvent,
)
from colonist_rl.planner.v10_rush_spend import _draw_value, _unseen_faces, choose_rush_spend


def position(hand=(0, 0, 1, 2, 3), dev=ZERO, resources=("SHEEP", "WHEAT", "ORE")):
    board = BoardSpec.from_hexes([(0, 0), (1, 0), (0, 1)], resources, [5, 6, 9])
    site = next(iter(set.intersection(*(set(v) for v in board.tile_vertices))))
    city = Action("BUILD_CITY", target=site)
    actions = (city, Action("BUY_DEVELOPMENT_CARD"), Action("END_TURN"))
    players = (
        PublicPlayer(0, 2, sum(hand), sum(dev)),
        *(PublicPlayer(i, 2, 3, 0) for i in range(1, 4)),
    )
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 9, 6, True),
        players,
        hand,
        dev,
        (Building(site, 0),),
        (),
        0,
        actions,
        bank=(15, 14, 16, 13, 11),
        development_cards_remaining=20,
    )


def test_first_draw_can_beat_a_productive_city_then_transitions_when_army_covered():
    view = position()
    city, buy, _ = view.legal_actions
    assert choose_rush_spend(view, city) is buy
    assert choose_rush_spend(view, buy, "city") is city
    player, *rivals = view.players
    covered = replace(
        view, development=(1, 0, 0, 0, 0), players=(replace(player, played_knights=2), *rivals)
    )
    assert choose_rush_spend(covered, buy) is city
    assert choose_rush_spend(replace(view, development_cards_remaining=1), buy) is city
    queued = replace(view, development=(0, 1, 1, 0, 0))
    assert choose_rush_spend(queued, buy) is city
    dead = position(resources=("WOOD", "BRICK", "WOOD"))
    assert choose_rush_spend(dead, dead.legal_actions[1]) is dead.legal_actions[0]


def test_blind_draw_gets_one_weighted_effect_and_public_events_are_counted_once():
    view = position()
    player, *rivals = view.players
    event = VisibleEvent(1, "PLAY_MONOPOLY", 2)
    seen = replace(view, events=(event, event))
    assert np.array_equal(_unseen_faces(seen), [14, 2, 1, 2, 5])
    values = [8.3, 3.9, 6.6, 3.6, 5.3]
    assert _draw_value(view, True, player, rivals) == pytest.approx(
        sum(n * u for n, u in zip((14, 2, 2, 2, 5), values, strict=True)) / 25
    )
    # A fully known VP-only remainder receives exactly one VP utility.
    only_vp = replace(view, rules=replace(view.rules, development_cards=(0, 0, 0, 0, 3)))
    assert _draw_value(only_vp, True, player, rivals) == pytest.approx(values[-1])


def test_bank_then_buy_and_empty_stock_or_depleted_bank():
    view = position(hand=(2, 0, 1, 1, 0))
    vertex = view.buildings[0].vertex
    edge = next(pair for pair in view.board.edges if vertex in pair)
    board = replace(view.board, ports=(Port(edge, "WOOD", 2),))
    wait = view.legal_actions[-1]
    trade = Action("MARITIME_TRADE", give=(2, 0, 0, 0, 0), receive=(0, 0, 0, 0, 1))
    view = replace(view, board=board, legal_actions=(wait, trade))
    assert choose_rush_spend(view, wait) is trade
    assert choose_rush_spend(replace(view, development_cards_remaining=0), wait) is wait
    assert choose_rush_spend(replace(view, bank=(15, 14, 16, 13, 0)), wait) is wait
    buy = Action("BUY_DEVELOPMENT_CARD")
    after = replace(view, hand=(0, 0, 1, 1, 1), legal_actions=(wait, buy))
    assert choose_rush_spend(after, wait) is buy


def test_play_early_knights_or_a_rich_monopoly_without_preroll_discard_exposure():
    view = position(hand=(1, 0, 1, 1, 0), dev=(1, 0, 1, 0, 0))
    roll, knight, wait = Action("ROLL"), Action("PLAY_KNIGHT_CARD"), Action("END_TURN")
    opening = replace(
        view, context=replace(view.context, has_rolled=False), legal_actions=(roll, knight)
    )
    assert choose_rush_spend(opening, roll) is knight
    assert choose_rush_spend(replace(opening, hand=(1, 1, 1, 2, 2)), roll) is roll
    ore = Action("PLAY_MONOPOLY", resource="ORE")
    alternatives = replace(view, legal_actions=(wait, knight, ore))
    assert choose_rush_spend(alternatives, wait) is ore
