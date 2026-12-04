import pytest

from tools import seat_graph_opening_match as match


def test_complete_rotations_and_resource_summary():
    rows = []
    for board in (8, 9):
        for seat in range(4):
            loser = (seat + 1) % 4
            stock = {"winner": loser, "sites": [0, 2], "resource_cards_per_36": [1, 0, 5, 3, 2]}
            stock["first_site_at_port"] = False
            legacy = dict(stock, sites=[8, 4], resource_cards_per_36=[0, 1, 1, 0, 2])
            candidate = dict(stock, winner=seat if board == 9 else loser)
            rows.append(
                {
                    "board": board,
                    "focal": seat,
                    "stock": stock,
                    "legacy_ssl": legacy,
                    "repaired": candidate,
                    "rl": candidate,
                }
            )
    result = match.summarize(rows)
    assert result["games_per_arm"] == 8
    assert result["arms"]["legacy_ssl"]["without_wheat"] == 8
    assert result["arms"]["stock"]["expected_cards_per_36"] == 11
    assert result["arms"]["repaired"]["both_sites_match_stock"] == 8
    diff = result["comparisons"]["rl_minus_stock"]
    assert (diff["gains"], diff["losses"], diff["difference_pp"]) == (4, 0, 50)
    assert diff["whole_board_bootstrap_95_pp"] == [0, 100]
    with pytest.raises(ValueError, match="four seats"):
        match.summarize(rows + [rows[0]])


def test_rejects_evaluation_overlap_in_any_training_split():
    match.validate_splits([10, 20], {"splits": {"train": [4], "development": [8]}})
    for split_name in ("train", "development", "rl_train"):
        with pytest.raises(ValueError, match=split_name):
            match.validate_splits([10, 20], {"splits": {split_name: [20]}})
    with pytest.raises(ValueError, match="overlapping boards"):
        match.validate_splits([10, 20], {"splits": {"train": [1, 2], "development": [2, 3]}})


def test_resumable_game_carries_verified_checkpoints_and_checks_chance(tmp_path, monkeypatch):
    game = {"winner": 1, "sites": [2, 4], "resource_cards_per_36": [1, 2, 3, 4, 5]}
    monkeypatch.setattr(match, "frozen_model", lambda *args: "old")
    monkeypatch.setattr(match, "repaired_model", lambda *args: "new")
    played = []

    def play(board, seat, seed, model):
        played.append(model)
        return game, [[1, 4], [2, 5]]

    monkeypatch.setattr(match, "get_game", play)
    args = {
        "seed": 90,
        "cache": tmp_path,
        "identity": "baseline",
        "legacy_path": "old.pt",
        "legacy_weights": "x",
    }
    match.assignment((8, 0), candidates={}, **args)
    warm = {"repaired": ("warm.pt", "y", "warm-weights")}
    match.assignment((8, 0), candidates=warm, **args)
    row = match.assignment((8, 0), candidates={**warm, "rl": ("rl.pt", "z", "rl-weights")}, **args)
    assert row["repaired"] == row["rl"] == game
    assert played == [None, "old", "new", "new"]
    with pytest.raises(ValueError, match="Stale results"):
        match.assignment((8, 0), candidates={"repaired": ("other.pt", "a", "changed")}, **args)
    monkeypatch.setattr(match, "get_game", lambda *args: (game, [[1, 6]]))
    with pytest.raises(RuntimeError, match="different dice"):
        match.assignment((8, 0), candidates={"different": ("another.pt", "b", "different")}, **args)
