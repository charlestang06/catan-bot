"""Controlled checks for paying on a draw and enumerating the actual stolen resource."""

import argparse
import json
from types import SimpleNamespace

import numpy as np
from experiment import ARENA, HERE
from steal import DRAW_COST, ROAD_COST, checks, hand_weights, opportunities, pay, thefts

from colonist_rl.contracts import Action, ResourceBelief


def check():
    checks()
    # Four wood can buy missing ore, but losing the last wheat also prevents the draw.
    h = np.zeros((1, 4, 5), int)
    h[0, 1] = [5, 0, 1, 1, 0]
    action = Action("MOVE_ROBBER", target=2, partner=1)
    moved, origins, weights = thefts(h, action, 0)
    rates = np.array([4, 4, 4, 4, 4])
    supply = np.array([19] * 5)
    gap = np.ones(len(origins), int)
    ready = np.zeros((len(origins), 6), int)
    sure, draw, plan = opportunities(moved, 1, gap, supply - moved.sum(1), rates, ready, [], False)
    assert not sure.any() and draw.tolist() == [True, False, False]
    chosen = moved.copy()
    pay(chosen, 1, rates, plan, draw, 0, supply)
    assert not chosen[0, 1].any() and np.all(chosen[0, 0] == np.array([1, 0, 0, 0, 0]))
    probability = float(weights @ draw)
    assert np.isclose(probability, 5 / 7)

    # A five-edge total is reachable with either two paid roads or one old Road Building.
    # Here the only guaranteed road-award price in this controlled menu is two roads.
    h = np.zeros((1, 4, 5), int)
    h[0, 1] = [0, 0, 1, 1, 1]
    ready = np.zeros((1, 6), int)
    project = [(2 * ROAD_COST, 2, 2)]
    budget = supply - h.sum(1)
    gap = np.array([3])
    _, unfunded, _ = opportunities(h, 1, gap, budget, rates, ready, project, False)
    assert not unfunded[0]
    ready[:, 3] = 1
    _, draw, plan = opportunities(h, 1, gap, budget, rates, ready, project, False)
    assert draw.tolist() == [True] and np.array_equal(plan[0][0], DRAW_COST)
    pay(h, 1, rates, plan, draw, 0, supply)
    assert not h.any()

    # Public moments can reweight two equally bounded candidates. Exact theft probabilities
    # within each candidate are retained regardless of how those candidates are weighted.
    h = np.zeros((2, 4, 5), int)
    h[0, 1, 0] = 3
    h[1, 1, 1] = 3
    v = SimpleNamespace(
        player_id=0, beliefs=(ResourceBelief(1, (3, 0, 0, 0, 0), (0,) * 5, (3,) * 5, (0.1,) * 5),)
    )
    weights2 = hand_weights(v, h)
    assert np.allclose(weights2["uniform"], [0.5, 0.5])
    assert 0.5 < weights2["belief"][0] <= 0.75 and np.isclose(weights2["belief"].sum(), 1)
    return {
        "four_to_one_win_draw_funded_after_robbery_by_card": {
            "wood": True,
            "sheep": False,
            "wheat": False,
        },
        "draw_funded_probability": probability,
        "one_old_road_building_and_development_purchase": True,
        "public_moment_weights": weights2["belief"].tolist(),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    result = check()
    path = HERE / "mechanics.json"
    if args.mode == "run":
        ARENA["dump"](path, result)
    else:
        assert ARENA["encode"](result) == ARENA["encode"](json.loads(path.read_bytes()))
    print(result)
