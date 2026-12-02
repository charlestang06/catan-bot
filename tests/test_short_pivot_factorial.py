import pytest

from tools.short_pivot_factorial import ARMS, BOARDS, SCHEDULE, contrast


def test_every_board_crosses_all_four_seats_and_two_tables():
    assert len(ARMS) == 6
    assert len(SCHEDULE) == 96
    for board in BOARDS:
        assert {(seat, table) for b, seat, table in SCHEDULE if b == board} == {
            (seat, table) for seat in range(4) for table in ("heuristics", "mixed")
        }


def test_pooled_effect_resamples_whole_crossed_boards():
    rows = {}
    for board in (1, 2):
        for table in ("heuristics", "mixed"):
            for seat in range(4):
                rows[board, seat, table, "recipe_raw"] = {"won": seat == 0}
                rows[board, seat, table, "learned_raw"] = {"won": seat < board}
    result = contrast(rows, (1, 2), ("heuristics", "mixed"), "learned_raw", "recipe_raw")
    assert result["wins_gained"] == 2
    assert result["wins_lost"] == 0
    assert result["win_rate_difference"] == pytest.approx(2 / 16)
    assert result["board_pair_sums"] == [0, 2]
