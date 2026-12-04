from dataclasses import replace
from math import comb

import pytest

from colonist_rl.contracts import VisibleEvent
from colonist_rl.planner.hidden_vp import (
    estimate_hidden_vp,
    holding_features,
    holding_log_weight,
    retained_fraction,
    unseen_development,
    vp_count_distribution,
)
from colonist_rl.simulator import corrected_game


def test_deck_odds_respect_inventory_and_exhaustion():
    assert vp_count_distribution(5, 20, 1) == pytest.approx((0.8, 0.2))
    five = vp_count_distribution(5, 15, 5)
    assert five[0] == pytest.approx(comb(15, 5) / comb(20, 5))
    assert vp_count_distribution(2, 1, 3, -1000) == (0, 0, 1)
    assert vp_count_distribution(0, 6, 3, 1000) == (1,)
    assert vp_count_distribution(0, 0, 0) == (1,)
    with pytest.raises(ValueError):
        vp_count_distribution(1, 0, 2)


def test_only_finished_eligible_turns_count_and_later_buys_dilute_evidence():
    city = VisibleEvent(2, "BUILD_CITY", 1, 1, give=(0, 0, 0, 2, 3))
    events = (VisibleEvent(1, "END_TURN", 0), city, city, VisibleEvent(3, "END_TURN", 1))
    assert holding_features(events, 1, 1) == (1, 1.25)
    assert holding_log_weight(events, 1, 1) > 0
    assert holding_features(events[1:], 1, 1) == (0, 0)  # left-censored
    new_card = (*events, VisibleEvent(4, "END_TURN", 0), VisibleEvent(5, "BUY_DEVELOPMENT_CARD", 1))
    assert holding_features(new_card, 1, 2) == (0.5, 0.625)
    assert retained_fraction(new_card, 1, 2) == 0.5
    assert holding_log_weight(new_card, 1, 1) == 0
    assert holding_features(
        (*new_card, VisibleEvent(6, "PLAY_KNIGHT_CARD", 1), VisibleEvent(7, "END_TURN", 1)), 1, 2
    ) == (0.5, 0.625)


def test_new_buys_free_roads_and_off_turn_rows():
    events = (
        VisibleEvent(1, "END_TURN", 1),
        VisibleEvent(2, "BUY_DEVELOPMENT_CARD", 2),
        VisibleEvent(3, "BUY_DEVELOPMENT_CARD", 2),
        VisibleEvent(4, "BUILD_ROAD", 2),
        VisibleEvent(5, "END_TURN", 2),
        VisibleEvent(6, "BUILD_CITY", 3, give=(0, 0, 0, 2, 3)),
        VisibleEvent(7, "END_TURN", 3),
    )
    assert holding_features(events, 2, 2) == (0, 0)
    assert holding_features(events, 2, 3) == (1 / 3, 0)
    assert holding_features(events, 0, 0) == (0, 0)


def test_real_observer_subtracts_own_cards_and_counts_public_plays_once():
    base = corrected_game().reset(seed=4)
    seat = (base.player_id + 1) % 4
    reveal = VisibleEvent(1, "PLAY_MONOPOLY", seat)
    view = replace(
        base,
        development=(0, 0, 0, 0, 3),
        events=(reveal, reveal, VisibleEvent(2, "PLAY_KNIGHT_CARD", seat)),
        players=tuple(
            replace(p, played_knights=2, development_count=1) if p.player_id == seat else p
            for p in base.players
        ),
    )
    rival = next(p for p in view.players if p.player_id == seat)
    assert unseen_development(view) == (2, 12, 5)
    estimate = estimate_hidden_vp(view, rival)
    assert estimate.probability_any == pytest.approx(2 / 19)
    assert estimate.expected_vp == estimate.probability_per_card == pytest.approx(2 / 19)
    # Practice trace may include the printing bot's own seat, so it must use only public knowledge.
    spectator = estimate_hidden_vp(view, rival, public_only=True)
    assert spectator.probability_per_card == pytest.approx(5 / 22)
    assert spectator == estimate_hidden_vp(
        replace(view, development=(0,) * 5), rival, public_only=True
    )
    assert (
        estimate_hidden_vp(view, replace(rival, development_count=0)).probability_per_card is None
    )
    with pytest.raises(ValueError):
        estimate_hidden_vp(view, next(p for p in view.players if p.player_id == view.player_id))
