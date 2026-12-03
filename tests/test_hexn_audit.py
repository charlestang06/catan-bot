import json

import pytest

from tools.hexn_audit import Game, audit_ladder, paired_contrast


def test_search_gain_pairs_both_seats_on_each_board():
    control = [Game(board, seat, 0) for board in (b"a", b"b") for seat in (0, 2)]
    treatment = [Game(game.board, game.seat, int(game.seat == 2)) for game in control]
    result = paired_contrast(treatment, control)
    assert result["gained_wins"] == 2
    assert result["difference_pp"] == 50.0
    assert result["board_paired_95_pp"] == [50.0, 50.0]
    with pytest.raises(ValueError, match="assignments"):
        paired_contrast(treatment, list(reversed(control)))


def test_ladder_awards_and_recorded_winners(tmp_path):
    path = tmp_path / "ladder.jsonl"
    completed = {
        "entrants": ["HexN-Ensemble", "human opponent"],
        "winner": 1,
        "awarded": None,
        "result": {"won": False, "ended_early": False, "opponent_resigned": False},
    }
    conceded = {
        **completed,
        "winner": None,
        "awarded": 0,
        "result": {"won": True, "ended_early": True, "opponent_resigned": True},
    }
    for row in (completed, conceded):
        row["result"]["opponent_rating_value"] = 2000
    path.write_text("\n".join(json.dumps(row) for row in (completed, conceded)))
    result = audit_ladder(path)
    assert (result["wins"], result["games"], result["awarded_games"]) == (1, 2, 1)
    assert result["opponent_resignations"] == 1
    assert result["anonymized_bands"]["performance_rating"] == 2000
    conceded["result"]["won"] = False
    path.write_text(json.dumps(conceded))
    with pytest.raises(ValueError, match="disagrees"):
        audit_ladder(path)
