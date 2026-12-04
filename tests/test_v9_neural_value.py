from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.planner import v9_neural_value as neural
from colonist_rl.planner.v9_learned import COLUMNS, Inventory, model
from colonist_rl.planner.v9_robber import _score_inventory, _SeatValue
from colonist_rl.simulator import corrected_game


def test_neural_residual_is_bounded_and_no_residual_reproduces_linear_score(monkeypatch):
    z = np.random.default_rng(12).normal(size=(10, 3, len(COLUMNS)))
    assert np.max(np.abs(neural.score_features(z) - z @ model())) <= 1
    fixed = neural.weights()
    monkeypatch.setattr(neural, "weights", lambda: (*fixed[:-1], np.zeros_like(fixed[-1])))
    np.testing.assert_allclose(neural.score_features(z), z @ model(), rtol=0, atol=0)


def test_new_city_and_changed_hand_remain_neural_afterstates():
    root = neural.NeuralInventory(
        4,
        1,
        0,
        False,
        False,
        3,
        (),
        (1, 2),
        0,
        np.array([1, 1, 0, 2, 3]),
        np.array([0.1, 0.1, 0.2, 0.2, 0.3]),
        np.array([4] * 5),
        23,
    )
    city = replace(root, points=5, cities=1)
    richer = city.hand + np.array([0, 0, 1, 0, 0])
    assert isinstance(city, neural.NeuralInventory)
    assert city.value(richer) == pytest.approx(replace(city, hand=richer).value())
    assert abs(city.value() - Inventory(**vars(city)).value()) <= 1


@pytest.mark.parametrize("remaining", [0, 1, 2, None])
def test_neural_and_robber_values_respect_deck_stock_before_and_after_a_purchase(
    remaining, monkeypatch
):
    view = corrected_game().reset(7)
    view = replace(
        view,
        development_cards_remaining=remaining,
        context=replace(view.context, turn_number=77),
    )
    seat = view.player_id
    player = next(p for p in view.players if p.player_id == seat)
    income = np.ones(5)
    economy = neural.NeuralEconomy(view, seat, view.hand)
    robber = _SeatValue(view, player, income)
    buy = "BUY_DEVELOPMENT_CARD"
    assert ((buy, None) in economy.options) == (buy in robber.options) == (remaining != 0)
    states = [(economy.root, robber.state, remaining != 0)]
    if remaining != 0:
        states.append((economy.options[buy, None], robber.options[buy], remaining != 1))

    scored = []
    score = neural.score_features

    def observe(design):
        scored.append(design.copy())
        return score(design)

    monkeypatch.setattr(neural, "score_features", observe)
    hands = np.array([[0, 0, 0, 2, 1], [0, 0, 1, 2, 2]])
    for index, (state, robber_state, can_buy_again) in enumerate(states):
        scored.clear()
        state = replace(state, income=income)
        values = [state.value(hand) for hand in hands]
        rows = np.stack(scored)
        assert (
            rows[:, COLUMNS.index("held_development")].tolist()
            == [player.development_count + index] * 2
        )
        assert rows[:, COLUMNS.index("stock_ORE")].tolist() == [1, 2]
        for name in ("dev_income", "late_dev_income"):
            assert rows[:, COLUMNS.index(name)].tolist() == [int(can_buy_again)] * 2
        assert rows[:, COLUMNS.index("dev_stock")].tolist() == [0, int(can_buy_again)]
        np.testing.assert_allclose(values, score(rows))
        # The robber uses the same masked features with the original linear weights.
        np.testing.assert_allclose(_score_inventory(robber_state, hands), rows @ model())
