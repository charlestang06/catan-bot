"""Check promotion through the two shipped game commands and the archived full game."""

import json
import os
import subprocess
import sys

import pytest

from colonist_rl.cli import main


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
def test_no_selection_plays_v10_at_all_four_seats(command, capsys):
    assert main([command, "--games", "1", "--max-game-steps", "8"]) == 0
    report = json.loads(capsys.readouterr().out)
    identity = "v9-neural-economic-value+robber-forecast+discard-value+v10-opening-market+v10-race+v10-contingent-market+forecast-hands"
    assert report["candidate_identity"] == report["baseline_identity"] == identity
    assert report["candidate"] == report["baseline"] == "v10"
    assert report["truncations"] == 1


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
@pytest.mark.parametrize(
    ("candidate", "baseline", "candidate_version", "baseline_version"),
    [
        ("v9-direct-price", "v9-negotiated", "v1", "v2"),
        ("v9-negotiated", "v9-direct-price", "v2", "v1"),
    ],
)
def test_fixed_classic_pricing_on_both_sides(
    command, candidate, baseline, candidate_version, baseline_version, capsys
):
    assert main([
        command, "--candidate", candidate, "--baseline", baseline,
        "--games", "1", "--max-game-steps", "8",
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["candidate_identity"] == f"public-planner-v9+purchase-market-{candidate_version}"
    assert report["baseline_identity"] == f"public-planner-v9+purchase-market-{baseline_version}"
    assert "focal_multi_recipient_offers" in report


def test_mixed_lineup_selects_both_fixed_prices_and_the_promoted_default(capsys):
    assert main([
        "evaluate", "--candidate", "v9", "--opponent-lineup", "v9-negotiated", "v9-direct-price",
        "v9", "--games", "1", "--max-game-steps", "8",
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["opponent_lineup_identities"] == [
        "public-planner-v9+purchase-market-v2", "public-planner-v9+purchase-market-v1",
        "v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1",
    ]


@pytest.mark.parametrize(
    ("options", "candidate", "baseline"),
    [
        (["--candidate", "v8"], "planner", "heuristic"),
        (["--candidate", "random", "--baseline", "v9"], "random", "v9"),
        (
            [
                "--candidate",
                "heuristic",
                "--opponent-lineup",
                "v9",
                "greedy_no_trade",
                "v9-dynamic-control",
            ],
            "heuristic",
            "heuristic",
        ),
    ],
)
def test_explicit_player_and_opponents_remain_selectable(options, candidate, baseline, capsys):
    assert main(["simulate", *options, "--games", "1", "--max-game-steps", "8"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["candidate"], report["baseline"]) == (candidate, baseline)
    if "--opponent-lineup" in options:
        assert report["opponent_lineup_identities"] == [
            "v9-neural-economic-value+robber-forecast+discard-value+purchase-market-v1",
            "plain-greedy-no-trade-v1",
            "public-planner-v9+purchase-market-v1",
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
@pytest.mark.parametrize(
    ("preset", "identity", "outcome", "offers", "audiences", "followups"),
    [
        (
            "v9-dynamic-control",
            "public-planner-v9+purchase-market-v1",
            (3, 7, 337),
            (27, 5),
            (6, 3),
            (15, 1),
        ),
        (
            "v9-discard-heuristic",
            "v9-neural-economic-value+robber-forecast+purchase-market-v1",
            (2, 7, 325),
            (18, 8),
            (10, 2),
            (9, 2),
        ),
    ],
    ids=["previous-dynamic-control", "previous-discard-heuristic"],
)
def test_supply_aware_v9_game_on_historical_board(
    tmp_path, preset, identity, outcome, offers, audiences, followups
):
    path = tmp_path / "game.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "colonist_rl",
            "simulate",
            "--candidate",
            preset,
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
    assert report["candidate"] == report["baseline"] == preset
    assert report["candidate_identity"] == report["baseline_identity"] == identity
    assert report["resolved_games"] == 1 and report["truncations"] == 0
    (row,) = report["outcomes"]
    assert (row["winner"], row["victory_points"], row["steps"]) == outcome
    assert (row["focal_offers"], row["focal_offers_accepted"]) == offers
    assert (row["focal_multi_recipient_offers"], row["focal_broadcast_offers"]) == audiences
    assert (row["focal_followup_offers"], row["focal_multi_deal_turns"]) == followups
