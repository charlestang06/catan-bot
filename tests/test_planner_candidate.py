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
        == "public-planner-v8+fourth-seat-road-grant+protected-pricing+conditional-logit-road-dev-v1+exact-need-v1"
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
    assert result["candidate_identity"] == "public-planner-v8+fourth-seat-road-grant"
    assert "focal_offers" not in result
    assert {row["seat"] for row in result["outcomes"]} == set(range(4))
    assert sorted(seat for seats in actor_seats.values() for seat in seats) == list(range(4))
    assert len(actor_seats) == 4


@pytest.mark.parametrize("pricing", [None, "learned", "protected"])
def test_cli_price_selection_controls_real_fallback_offers(capsys, monkeypatch, pricing):
    from colonist_rl.planner.exact_trade import meets_trade_requirements
    from colonist_rl.simulator import FourPlayerGame

    sent = []
    original = FourPlayerGame.offer_trade

    def record(env, offer):
        if offer.proposer == 0:
            assert meets_trade_requirements(env.observe(offer.proposer), offer)
            sent.append(offer)
        return original(env, offer)

    monkeypatch.setattr(FourPlayerGame, "offer_trade", record)
    status = main(
        [
            "simulate", "--candidate", "planner",
            *(["--planner-pricing", pricing] if pricing else []),
            "--games", "1", "--seed", "981564000",
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert status == 0 and result["resolved_games"] == 1
    suffix = "protected-pricing-v1" if pricing == "protected" else (
        "protected-pricing+conditional-logit-road-dev-v1"
    )
    assert result["candidate_identity"] == f"public-planner-v8+fourth-seat-road-grant+{suffix}+exact-need-v1"
    assert 0 < len(sent) == result["focal_offers"]
    assert any(offer.offer_id.startswith("choice-") for offer in sent) == (pricing != "protected")


def test_existing_bank_experiment_routes_its_actor_with_learned_pricing(capsys):
    status = main(
        [
            "simulate", "--candidate", "planner", "--bank-settlement", "selective",
            "--planner-pricing", "learned", "--planner-trade-timing", "after-abstention",
            "--games", "1", "--max-game-steps", "24",
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert status == 0
    assert result["candidate_identity"] == (
        "public-planner-v7+bank-settlement-selective"
        "+protected-pricing+conditional-logit-road-dev-v1+after-abstention"
    )


def test_learned_pricing_requires_enabled_planner_offers():
    with pytest.raises(ValueError, match="learned pricing requires enabled focal planner"):
        evaluation.evaluate_blocks(
            board_seeds=[413], candidate="planner", no_offers=True, planner_pricing="learned"
        )


@pytest.mark.parametrize("evaluate", [evaluation.evaluate_blocks, training.evaluate])
def test_python_planner_evaluation_initiates_priced_offers_by_default(evaluate):
    result = evaluate(board_seeds=[189201001], candidate="planner", max_game_steps=160)
    assert result.get("focal_offers", 0) > 0
    assert (
        result["candidate_identity"]
        == "public-planner-v8+fourth-seat-road-grant+protected-pricing+conditional-logit-road-dev-v1+exact-need-v1"
    )


def test_native_opponent_protocol_keeps_implicit_planner_offers_disabled():
    from colonist_rl.native_opponents import NATIVE_IDS

    result = evaluation.evaluate_blocks(
        board_seeds=[413], candidate="planner", baseline=NATIVE_IDS[0], deadline=0.0
    )
    assert result["candidate_identity"] == "public-planner-v8+fourth-seat-road-grant"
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
