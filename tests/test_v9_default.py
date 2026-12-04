"""Check promotion through the two shipped game commands and the archived full game."""

import json
import os
import subprocess
import sys

import pytest

from colonist_rl.cli import main


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
def test_no_selection_plays_v9_at_all_four_seats(command, capsys):
    assert main([command, "--games", "1", "--max-game-steps", "8"]) == 0
    report = json.loads(capsys.readouterr().out)
    identity = "public-planner-v9+purchase-market-v1"
    assert report["candidate_identity"] == report["baseline_identity"] == identity
    assert report["candidate"] == report["baseline"] == "v9"
    assert report["truncations"] == 1


@pytest.mark.parametrize(
    ("options", "candidate", "baseline"),
    [
        (["--candidate", "v8"], "planner", "heuristic"),
        (["--candidate", "random", "--baseline", "v9"], "random", "v9"),
        (
            ["--candidate", "v9-direct-price", "--baseline", "v9-negotiated"],
            "v9-direct-price",
            "v9-negotiated",
        ),
        (
            ["--candidate", "heuristic", "--opponent-lineup", "v9", "greedy_no_trade", "v9-negotiated"],
            "heuristic",
            "heuristic",
        ),
    ],
)
def test_explicit_player_and_opponents_remain_selectable(options, candidate, baseline, capsys):
    assert main(["simulate", *options, "--games", "1", "--max-game-steps", "8"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["candidate"], report["baseline"]) == (candidate, baseline)
    if candidate == "v9-direct-price":
        assert report["candidate_identity"] == "public-planner-v9+purchase-market-v1"
        assert report["baseline_identity"] == "public-planner-v9+purchase-market-v2"
    if "--opponent-lineup" in options:
        assert report["opponent_lineup_identities"] == [
            "public-planner-v9+purchase-market-v1",
            "plain-greedy-no-trade-v1",
            "public-planner-v9+purchase-market-v2",
        ]


def test_checkpoint_still_selects_graph_with_legacy_opponents(tmp_path, capsys):
    from colonist_rl.policy import GraphPolicy
    from colonist_rl.training import save_checkpoint

    path = tmp_path / "policy.pt"
    save_checkpoint(path, GraphPolicy(hidden_size=8), steps=0)
    assert (
        main(["evaluate", "--checkpoint", str(path), "--games", "1", "--max-game-steps", "8"]) == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert (result["candidate"], result["baseline"]) == ("graph", "heuristic")


@pytest.mark.gameplay
def test_direct_pricing_completes_supply_aware_game_with_multi_deal_turns(tmp_path):
    # Same board as the published game; current supply-aware policy trajectory.
    # The archived policy still reproduces its original 249-step receipt.
    path = tmp_path / "game.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "colonist_rl",
            "simulate",
            "--candidate",
            "v9-direct-price",
            "--games",
            "1",
            "--seed",
            "497620433",
            "--output",
            str(path),
        ],
        env={**os.environ, "PYTHONHASHSEED": "917406"},
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    report = json.loads(path.read_text())
    assert report["resolved_games"] == 1 and report["truncations"] == 0
    (row,) = report["outcomes"]
    assert (row["winner"], row["victory_points"], row["steps"]) == (3, 7, 337)
    assert (row["focal_offers"], row["focal_offers_accepted"]) == (27, 5)
    assert (row["focal_multi_recipient_offers"], row["focal_broadcast_offers"]) == (6, 3)
    assert (row["focal_followup_offers"], row["focal_multi_deal_turns"]) == (15, 1)
