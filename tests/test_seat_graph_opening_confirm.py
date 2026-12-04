import pytest

from tools.seat_graph_opening_confirm import summarize


def test_confirmation_counts_changes_on_matched_boards_and_seats():
    rows = []
    for board in (14, 15):
        for seat in range(4):
            other = (seat + 1) % 4
            stock = {
                "winner": seat if seat == 0 else other,
                "sites": [2, 7],
                "resource_cards_per_36": [4, 5, 3, 0, 8],
            }
            repaired = {
                **stock,
                "winner": seat if board == 14 and seat in (1, 2, 3) else other,
                "sites": [3, 9] if board == 14 else stock["sites"],
            }
            rows.append({"board": board, "focal": seat, "stock": stock, "repaired": repaired})
    result = summarize(rows, [14, 15])
    assert (result["arms"]["stock"]["wins"], result["arms"]["repaired"]["wins"]) == (2, 3)
    assert (result["gains"], result["losses"], result["difference_pp"]) == (3, 2, 12.5)
    assert result["board_net_wins"] == {14: 2, 15: -1}
    assert result["whole_board_bootstrap_95_pp"] == [-25, 50]
    assert result["arms"]["stock"]["expected_cards_per_36"] == 20
    assert result["arms"]["repaired"]["without_wheat"] == 8
    assert result["both_sites_match_stock"] == 4
    for incomplete in (rows[:-1], rows + [rows[0]], rows[:4], []):
        with pytest.raises(ValueError, match="all four seats"):
            summarize(incomplete, [14, 15])
    with pytest.raises(ValueError, match="winner"):
        summarize([{**rows[0], "stock": {**rows[0]["stock"], "winner": None}}, *rows[1:]], [14, 15])
