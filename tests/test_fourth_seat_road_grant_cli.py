import json

import pytest

from colonist_rl.cli import main
from colonist_rl.evaluation import evaluate_blocks


@pytest.mark.parametrize("command", ["simulate", "evaluate"])
def test_fourth_seat_grant_cli_reports_both_sites_only_for_seat_four(command, capsys):
    assert (
        main(
            [
                command,
                "--candidate",
                "planner",
                "--no-planner-trades",
                "--games",
                "4",
                "--max-game-steps",
                "20",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["candidate_identity"] == "public-planner-v8+fourth-seat-road-grant"
    rows = result["outcomes"]
    assert all(row["fourth_seat_grant_decision"] is None for row in rows[:3])
    decision = rows[3]["fourth_seat_grant_decision"]
    assert len(decision["stock_pair"]) == 2
    assert sorted(decision["stock_pair"]) == sorted(decision["selected_pair"])
    assert not rows[3]["fourth_seat_grant_fallback"]


def test_nonplanner_cannot_enable_fourth_seat_grant(capsys):
    with pytest.raises(SystemExit):
        main(["evaluate", "--fourth-seat-road-grant"])
    assert "--fourth-seat-road-grant requires --candidate planner" in capsys.readouterr().err
    with pytest.raises(ValueError, match="fourth_seat_road_grant"):
        evaluate_blocks(board_seeds=[11], fourth_seat_road_grant=True)


def test_cli_opt_out_restores_original_planner(capsys):
    main(["simulate", "--candidate", "planner", "--no-fourth-seat-road-grant", "--games", "1", "--max-game-steps", "20"])
    result = json.loads(capsys.readouterr().out)
    assert "fourth-seat-road-grant" not in result["candidate_identity"]
    assert "fourth_seat_grant_decision" not in result["outcomes"][0]
