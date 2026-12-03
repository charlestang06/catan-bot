"""Regression fixtures for opt-in v6 dispatch and finish protection."""

import json

import pytest
from bridge import HERE, LearnedFallbackPolicy, PassAwarePlanner
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.turn_win_search import search_turn_win
from test_learned_trade import view_fixture


def forbidden(*args):
    raise AssertionError("pass model called outside the learned fallback")


def fixture(name):
    path = HERE.parents[1] / "finish-protected-pricing" / f"{name}-root.json"
    return view_from_dict(json.loads(path.read_bytes()))


def test_native_protected_send_and_requested_finish_beat_veto():
    v = fixture("nonwinning")
    native, bridge = PlannerPolicy(), PassAwarePlanner(forbidden)
    assert native.identity == bridge.identity == "public-planner-v6"
    assert type(bridge).act is type(native).act
    assert bridge.propose(v) == native.propose(v) and bridge.propose(v) is not None
    assert bridge.considered is None
    win = fixture("winning")
    proof = search_turn_win(win).proof
    assert proof is not None and bridge.propose(win) is None
    assert bridge.act(win) == native.act(win) == proof.action


@pytest.mark.parametrize("skip", [True, False])
def test_gate_only_sees_revalidated_learned_terms(skip):
    view = view_fixture()
    proposed = LearnedFallbackPolicy().propose(view)
    assert proposed is not None and PlannerPolicy().propose(view) is None
    seen = []

    def score(v, o):
        seen.append((v, o))
        return skip

    p = PassAwarePlanner(score)
    chosen = p.propose(view)
    assert seen == [(view, proposed)] and p.withheld is skip and p.considered == proposed
    assert chosen == (None if skip else proposed)
