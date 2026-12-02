import pytest

from tools.joint_strategy_study import ARMS, SCHEDULE, contrast, validate_pair


def test_factorial_schedule_keeps_both_lineups_and_all_focal_seats():
    assert len(SCHEDULE) == 64
    assert {table for _, _, table in SCHEDULE} == {"heuristics", "mixed"}
    assert all(
        sorted(seat for b, seat, _ in SCHEDULE if b == board) == list(range(4))
        for board, _, _ in SCHEDULE
    )
    assert len(ARMS) == 9


def test_live_pair_rejects_timing_coupling_drift_and_mismatched_no_switch():
    left = {
        "setup": [1],
        "rolls": [[0, 6], [1, 7]],
        "trace_sha256": "same",
        "winner": 0,
        "steps": 12,
    }
    assert validate_pair(left, left, identity=True) is None
    with pytest.raises(ValueError, match="roll"):
        validate_pair(left, {**left, "rolls": [[0, 8]]})
    with pytest.raises(ValueError, match="identity"):
        validate_pair(left, {**left, "trace_sha256": "different"}, identity=True)


def test_paired_contrast_counts_gains_losses_and_groups_by_whole_board():
    rows = {}
    for board in (1, 2):
        for seat in range(4):
            rows[(board, seat, "raw_raw")] = {"won": seat == 0}
            rows[(board, seat, "recipe_raw")] = {"won": seat < board}
    result = contrast(rows, (1, 2), "recipe_raw", "raw_raw")
    assert result["wins_gained"] == 1
    assert result["wins_lost"] == 0
    assert result["win_rate_difference"] == pytest.approx(1 / 8)
