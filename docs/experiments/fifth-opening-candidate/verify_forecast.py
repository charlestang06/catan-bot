"""Reproduce the public-transition and funding checks on development inputs."""
from copy import deepcopy
from dataclasses import fields
import hashlib
import itertools
import json
from pathlib import Path
import random

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from tools.turn_win_study import _driver, _step
from fallback import EXPANSION, FOLLOWUP, _buy_expansion, _can_pay, first_road_view

HERE = Path(__file__).resolve().parent
BOARDS = [7771, 7772]
SEATS = [0, 1, 2, 3]
HAND_SEED = 987654
HAND_COUNT = 1000


def check_roads():
    checked = []
    for board in BOARDS:
        for seat in SEATS:
            match = _driver(board, seat)
            while match.view.player_id != seat:
                _step(match, match.policies[match.view.player_id].act(match.view))
            menu = match.view.legal_actions
            for site in menu:
                fork = deepcopy(match)
                projected = first_road_view(fork.view, site.target)
                choice = next(a for a in fork.view.legal_actions if a.target == site.target)
                _step(fork, choice)
                mismatches = [f.name for f in fields(projected)
                              if getattr(projected, f.name) != getattr(fork.view, f.name)]
                if mismatches:
                    raise AssertionError((board, seat, site.target, mismatches))
            checked.append({"board": board, "seat_index": seat, "legal_transitions": len(menu)})
    return checked


def remainders(hand, cost, ratios):
    # Reserve the demanded ingredients and enumerate every set of exchanges
    # with just enough received cards to fill the remaining missing ingredients.
    spare = np.maximum(hand - cost, 0)
    missing = np.maximum(cost - hand, 0).sum()
    choices = (range(1 + int(n // r)) for n, r in zip(spare, ratios, strict=True))
    return {tuple(spare - np.asarray(trades) * ratios)
            for trades in itertools.product(*choices) if sum(trades) == missing}


def check_funding():
    rng = random.Random(HAND_SEED)
    funded_residuals = 0
    for _ in range(HAND_COUNT):
        hand = np.array([rng.randrange(9) for _ in range(5)])
        ratios = np.array([rng.randrange(2, 5) for _ in range(5)])
        possible = remainders(hand, EXPANSION, ratios)
        bought, remaining = _buy_expansion(hand[None], ratios)
        assert bool(bought[0]) == bool(possible)
        if bought[0]:
            assert tuple(remaining[0]) in possible
            funded_residuals += 1
        for flag, cost in zip(_can_pay(hand[None], ratios)[0], FOLLOWUP, strict=True):
            assert bool(flag) == bool(remainders(hand, cost, ratios))
    return funded_residuals


if __name__ == "__main__":
    roads = check_roads()
    receipt = {
        "scope": "Development-only equivalence checks prior to examining evaluation panels.",
        "backend": verify_engine_installation(),
        "sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in [Path(__file__), HERE / "fallback.py"]},
        "development_roots": roads,
        "exact_public_transitions": sum(r["legal_transitions"] for r in roads),
        "economy_rng_seed": HAND_SEED, "hands_and_ratio_vectors": HAND_COUNT,
        "affordability_comparisons": 4 * HAND_COUNT,
        "attainable_post_purchase_residuals_checked": check_funding(),
    }
    report = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    (HERE / "forecast-parity.json").write_text(report)
    print(report, end="")
