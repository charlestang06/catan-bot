"""Recheck actual league menus and the public information used to change their sites."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import pytest
from candidate import ExpansionChoicePlanner, income_at, wait_for_point

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import board_production

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "datasets/stac-decisions-v1/development"
IDS = {"s2-league5-game3:ordinary:77", "s2-league5-game3:ordinary:94"}


@pytest.fixture(scope="module")
def roots():
    def selected(name):
        with gzip.open(DATA / name, "rt") as stream:
            return {r["id"]: r for r in map(json.loads, stream) if r["id"] in IDS}

    rows = selected("decisions.jsonl.gz")
    labels = selected("labels.jsonl.gz")
    return {
        key: (view_from_dict(rows[key]["observation"]), labels[key]["human_action"])
        for key in sorted(IDS)
    }


@pytest.mark.parametrize(("event", "human_site", "changed_site"), [(77, 40, 17), (94, 17, 4)])
def test_small_forecast_difference_disagrees_with_the_human_at_two_real_roots(
    roots, event, human_site, changed_site
):
    view, human = roots[f"s2-league5-game3:ordinary:{event}"]
    stock = PlannerPolicy()
    challenger = ExpansionChoicePlanner()
    assert stock.trade_identity == challenger.trade_identity
    assert stock.propose(view) == challenger.propose(view)
    baseline, move = stock.act(view), challenger.act(view)
    assert baseline.kind == human["kind"] == move.kind == "BUILD_SETTLEMENT"
    assert baseline.target == human["target"] == human_site
    assert move.target == challenger.destination_plan.target == changed_site
    assert any(action is move for action in view.legal_actions)
    assert challenger.act(view) is move and challenger.stats["fired"] == 1
    (change,) = challenger.decisions
    assert change["stock"]["mean_wait"] - change["selected"]["mean_wait"] == 1 / 32


def test_challenger_preserves_v8_when_the_same_build_is_near_the_finish(roots):
    view, _ = roots["s2-league5-game3:ordinary:77"]
    players = tuple(
        replace(p, victory_points=8) if p.player_id == view.player_id else p for p in view.players
    )
    late = replace(view, players=players)
    candidate = ExpansionChoicePlanner()
    assert candidate.act(late) == PlannerPolicy().act(late)
    assert not candidate.decisions


def test_spending_last_settlement_restricts_the_followup_to_a_city(roots):
    view, _ = roots["s2-league5-game3:ordinary:77"]
    board = board_production(view.board)
    actor = next(p for p in view.players if p.player_id == view.player_id)
    action = next(a for a in view.legal_actions if a.kind == "BUILD_SETTLEMENT" and a.target == 40)
    total_income = sum(
        b.level * income_at(view, board, b.vertex)
        for b in view.buildings
        if b.owner == view.player_id
    )
    evaluation = wait_for_point(
        view,
        replace(actor, settlements_left=1),
        board,
        income_at(view, board, 40),
        total_income + view.hand,
        action,
    )
    assert 0 < evaluation["mean_wait"] < 12
    assert evaluation["safe_connected_sites"] == evaluation["safe_one_road_sites"] == []
