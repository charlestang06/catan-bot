"""Exercise repeated requests, single use and certified-win protection on an earlier fork."""

import gzip
import json
import runpy
from dataclasses import replace
from pathlib import Path

import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy

HERE = Path(__file__).resolve().parent
CardFirstPlanner = runpy.run_path(str(HERE / "candidate.py"))["CardFirstPlanner"]


@pytest.fixture(scope="module")
def view():
    with gzip.open(HERE.parent / "boards.jsonl.gz", "rt") as stream:
        first = json.loads(next(stream))
    assert first["board"] == 997431000
    return view_from_dict(first["observation"])


def test_card_comes_from_menu_and_is_purchased_at_most_once(view):
    policy, stock = CardFirstPlanner(), PlannerPolicy()
    assert stock.trade_identity == policy.trade_identity
    assert stock.propose(view) == policy.propose(view)
    assert stock.act(view).kind == "BUILD_SETTLEMENT"
    card = next(a for a in view.legal_actions if a.kind == "BUY_DEVELOPMENT_CARD")
    assert policy.act(view) is card
    same = replace(view, legal_actions=tuple(replace(a) for a in view.legal_actions))
    assert policy.act(same) is next(a for a in same.legal_actions if a.kind == card.kind)
    new = replace(view, context=replace(view.context, version=view.context.version + 1))
    assert policy.act(new) == stock.act(new)
    assert len(policy.decisions) == policy.stats["fired"] == 1


def test_certified_winning_first_move_survives_a_competing_legal_card(view, monkeypatch):
    stock = PlannerPolicy().act(view)

    def certified(policy, observation):
        assert observation is view
        policy._finisher.certified_action = stock
        return stock

    monkeypatch.setattr(PlannerPolicy, "act", certified)
    policy = CardFirstPlanner()
    assert policy.act(view) is stock
    assert policy.stats == {"eligible": 1, "protected_win": 1} and not policy.decisions
