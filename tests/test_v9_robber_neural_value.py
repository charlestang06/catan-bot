"""Real disagreement positions for both branches of the combined directed V9 policy."""

import gzip
import json
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.dynamic_play import dynamic_v9_player
from colonist_rl.planner import V9Policy, v9_neural_value
from colonist_rl.planner.v9_neural_value import NeuralValuePolicy
from colonist_rl.planner.v9_robber import RobberPolicy
from colonist_rl.planner.v9_robber_neural_value import RobberNeuralValuePolicy

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/experiments"


def archived_row(path, field, value):
    with gzip.open(ARCHIVE / path, "rt") as stream:
        return next(row for row in map(json.loads, stream) if row[field] == value)


def test_combined_uses_standalone_robber_forecast_on_human_turn_seven(monkeypatch):
    row = archived_row(
        "second-tournament-replay/player-views/s2-league5-game1.jsonl.gz", "sql_action", 27
    )
    assert row["strict_public_prefix"]
    view = view_from_dict(row["observation"])
    incumbent = V9Policy().act(view)
    assert incumbent is NeuralValuePolicy().act(view)
    assert incumbent == Action("MOVE_ROBBER", target=12, partner=0)

    def unexpected_neural_score(_design):
        raise AssertionError("robber forecasts use their own fitted linear valuation")

    monkeypatch.setattr(v9_neural_value, "score_features", unexpected_neural_score)
    policy = RobberNeuralValuePolicy()
    move = policy.act(view)
    assert move is RobberPolicy().act(view)
    assert dynamic_v9_player().act(view) is move
    assert dynamic_v9_player("v9-dynamic-control").act(view) is incumbent
    assert move == Action("MOVE_ROBBER", target=5, partner=0)
    assert policy.search_counts["robber_changed"] == 1


def test_combined_builds_the_neural_settlement_on_turn_twenty_one():
    row = archived_row("waiting-cost-pricer/forks/games.jsonl.gz", "board", 997781007)
    view = view_from_dict(row["observation"])
    incumbent = V9Policy().act(view)
    assert incumbent is RobberPolicy().act(view)
    assert incumbent == Action("END_TURN")
    policy = RobberNeuralValuePolicy()
    move = policy.act(view)
    assert move is NeuralValuePolicy().act(view)
    assert dynamic_v9_player().act(view) is move
    assert dynamic_v9_player("v9-dynamic-control").act(view) is incumbent
    assert move == Action("BUILD_SETTLEMENT", target=38)
    assert policy.learned_counts["menus"] == 1
    assert not policy.search_counts["robber_menus"]
