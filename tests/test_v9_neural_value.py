from dataclasses import replace

import numpy as np
import pytest

from colonist_rl.planner import v9_neural_value as neural
from colonist_rl.planner.v9_learned import COLUMNS, Inventory, model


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
