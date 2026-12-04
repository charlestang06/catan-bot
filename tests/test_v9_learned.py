import json
from pathlib import Path

import numpy as np
import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import V9Policy
from colonist_rl.planner.turn_win_search import search_turn_win
from colonist_rl.planner.v9_learned import COLUMNS, LearnedPolicy, LocalEconomy, features, model

CASES = Path(__file__).parents[1] / "docs/experiments/finish-protected-pricing"


def load(stem):
    return view_from_dict(json.loads((CASES / (stem + "-root.json")).read_text()))


def test_runtime_uses_the_same_feature_transform_as_batched_training():
    x = load("nonwinning")
    e = LocalEconomy(x, x.player_id, x.hand)
    r = e.root
    fields = (
        r.points,
        r.cards,
        r.knights,
        r.army,
        r.road_award,
        r.length,
        bool(r.sites),
        len(r.homes),
        r.cities,
        r.hand,
        r.income,
        r.ratios,
        r.turn,
    )
    single = features(*fields)
    batch = features(*(np.stack((v, v)) for v in fields))
    assert single.shape == (len(COLUMNS),)
    assert np.array_equal(single, batch[0]) and np.isfinite(model()).all()
    assert np.isclose(r.value(), batch[1] @ model())


@pytest.mark.parametrize("policy_type", [LearnedPolicy, V9Policy])
def test_fitted_uncertain_choice_preserves_proved_winning_plan(policy_type):
    v = load("winning")
    proof = search_turn_win(v).proof
    policy = policy_type()
    assert proof and policy.act(v) == proof.action and policy.propose(v) is None


def test_live_menu_returns_an_offered_legal_action():
    v = load("nonwinning")
    p = LearnedPolicy()
    assert p.act(v) in v.legal_actions
