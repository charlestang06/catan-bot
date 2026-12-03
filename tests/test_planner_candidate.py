"""Exercise the combined planner through the public simulator entry points."""

import json

import pytest

from colonist_rl import evaluation, training
from colonist_rl.cli import main
from colonist_rl.policy import GraphPolicy


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
def test_cli_runs_named_planner_candidate(command, capsys):
    status = main([command, "--candidate", "planner", "--games", "1", "--max-game-steps", "24"])

    assert status == 0
    result = json.loads(capsys.readouterr().out)
    assert result["candidate"] == "planner"
    assert (
        result["candidate_identity"]
        == "public-planner-v7+protected-pricing+conditional-logit-road-dev-v1"
    )
    assert result["action_mode"] == "deterministic_planner"
    assert result["baseline"] == "heuristic"
    assert result["no_offers"] is False
    assert result["games"] == 1
    assert result["learner_decisions"] > 0


def test_named_planner_runs_each_seat_with_a_fresh_actor_and_corrected_topology(monkeypatch):
    from colonist_rl.planner import PlannerPolicy

    games = []
    corrected_game = evaluation.corrected_game
    actor_seats = {}
    act = PlannerPolicy.act

    def record_game(**kwargs):
        game = corrected_game(**kwargs)
        games.append(game)
        return game

    def record_act(actor, view):
        actor_seats.setdefault(actor, set()).add(view.player_id)
        return act(actor, view)

    monkeypatch.setattr(evaluation, "corrected_game", record_game)
    monkeypatch.setattr(PlannerPolicy, "act", record_act)
    result = evaluation.evaluate_blocks(
        board_seeds=[413], candidate="planner", max_game_steps=24, no_offers=True
    )

    assert result["games"] == len(games) == 4
    assert result["candidate_identity"] == "public-planner-v7"
    assert "focal_offers" not in result
    assert {row["seat"] for row in result["outcomes"]} == set(range(4))
    assert sorted(seat for seats in actor_seats.values() for seat in seats) == list(range(4))
    assert len(actor_seats) == 4


@pytest.mark.parametrize("evaluate", [evaluation.evaluate_blocks, training.evaluate])
def test_python_planner_evaluation_initiates_priced_offers_by_default(evaluate):
    result = evaluate(board_seeds=[189201001], candidate="planner", max_game_steps=160)
    assert result.get("focal_offers", 0) > 0
    assert (
        result["candidate_identity"]
        == "public-planner-v7+protected-pricing+conditional-logit-road-dev-v1"
    )


def test_native_opponent_protocol_keeps_implicit_planner_offers_disabled():
    from colonist_rl.native_opponents import NATIVE_IDS

    result = evaluation.evaluate_blocks(
        board_seeds=[413], candidate="planner", baseline=NATIVE_IDS[0], deadline=0.0
    )
    assert result["candidate_identity"] == "public-planner-v7"
    assert "focal_offers" not in result


def test_named_planner_rejects_a_supplied_graph_policy():
    with pytest.raises(ValueError, match="planner candidate cannot be combined with a policy"):
        evaluation.evaluate_blocks(
            GraphPolicy(8), board_seeds=[413], candidate="planner", max_game_steps=24
        )


def test_cli_rejects_planner_and_checkpoint(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        main(["evaluate", "--candidate", "planner", "--checkpoint", str(tmp_path / "missing.pt")])

    assert error.value.code == 2
    assert "--candidate planner cannot be combined with --checkpoint" in capsys.readouterr().err
