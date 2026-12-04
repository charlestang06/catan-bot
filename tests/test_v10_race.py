from dataclasses import replace

import numpy as np

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import (
    ZERO,
    Action,
    Building,
    DecisionContext,
    Observation,
    PublicPlayer,
    ResourceBelief,
)
from colonist_rl.planner.v10_race import _after_root, _produce, choose_race_action, race_scores


def _race(*, rival_points=9, own_points=9):
    board = BoardSpec.from_hexes([(0, 0)], ["DESERT"], [0])
    hands = [(0, 0, 1, 1, 1), (0, 0, 0, 2, 3), ZERO, ZERO]
    return Observation(
        0,
        board,
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, 329, 80, True),
        tuple(
            PublicPlayer(i, vp, sum(h), 0)
            for i, (vp, h) in enumerate(zip((own_points, rival_points, 2, 2), hands))
        ),
        hands[0],
        ZERO,
        (Building(0, 1),),
        (),
        0,
        (Action("END_TURN"), Action("BUY_DEVELOPMENT_CARD")),
        tuple(ResourceBelief(i, h, h, h, ZERO, True) for i, h in enumerate(hands) if i),
        development_cards_remaining=25,
    )


def test_only_a_rival_with_a_winning_purchase_justifies_taking_the_draw_now():
    hot = _race()
    wait, draw = hot.legal_actions
    assert race_scores(hot, wait) == {wait: 0, draw: 2}
    assert choose_race_action(hot, wait) is draw
    assert race_scores(hot, wait, model_rivals=False) == {wait: 2, draw: 2}
    assert choose_race_action(hot, wait, model_rivals=False) is wait
    cool = _race(rival_points=7)
    assert race_scores(cool, wait) == {wait: 2, draw: 2}
    assert choose_race_action(cool, wait) is wait


def test_held_cards_empty_deck_inconsistent_hands_and_existing_wins():
    v = _race()
    wait, draw = v.legal_actions
    for unavailable in (
        replace(v, context=replace(v.context, has_rolled=False)),
        replace(v, development_cards_remaining=0),
        replace(
            v,
            players=tuple(
                replace(p, resource_count=1) if p.player_id == 1 else p for p in v.players
            ),
        ),
        _race(own_points=5),
        replace(v, legal_actions=(wait, draw, Action("BUILD_CITY", target=0))),
    ):
        assert not race_scores(unavailable, wait)


def test_root_city_updates_stock_hand_bank_and_production_and_wait_preserves_view():
    view = _race(own_points=8)
    view = replace(view, buildings=(Building(0, 0),), hand=(0, 0, 0, 2, 3), bank=(12,) * 5)
    assert _after_root(view, Action("END_TURN")) is view
    after = _after_root(view, Action("BUILD_CITY", target=0))
    assert after.hand == ZERO and after.bank == (12, 12, 12, 14, 15)
    assert after.players[0].victory_points == 9 and after.buildings[0].level == 2
    assert after.players[0].cities_left == view.players[0].cities_left - 1
    assert after.players[0].settlements_left == view.players[0].settlements_left + 1


def test_projected_seven_returns_exact_half_to_public_bank():
    hands = np.array([[[1, 3, 3, 1, 1], [1, 0, 0, 0, 0], [0] * 5, [0] * 5]])
    bank = np.array([[1] * 5])
    total = hands.sum(axis=1) + bank
    _produce(
        hands,
        bank,
        np.zeros((13, 4, 5), int),
        np.zeros((1, 4, 5), int),
        np.array([0]),
        np.array([0]),
        np.array([7]),
        7,
    )
    assert hands[0, 0].sum() == 5
    np.testing.assert_array_equal(total, hands.sum(axis=1) + bank)
