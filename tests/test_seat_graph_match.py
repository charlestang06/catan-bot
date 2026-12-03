import pytest
import torch

from colonist_rl.seat_graph import SeatGraphPolicy
from tools.seat_graph_match import frozen_model, summarize
from tools.seat_graph_study import parameter_digest


def test_matched_wins_and_board_interval():
    rows = [
        {
            "board": board,
            "focal": seat,
            "stock_winner": (seat + 1) % 4,
            "ssl_on_winner": seat if board == 10 else (seat + 1) % 4,
            "ssl_off_winner": (seat + 1) % 4,
        }
        for board in (10, 11)
        for seat in range(4)
    ]
    result = summarize(rows)
    assert result["wins"] == {"stock": 0, "ssl_on": 4, "ssl_off": 0}
    assert result["comparisons"]["ssl_on_minus_stock"] == {
        "gained_wins": 4,
        "lost_wins": 0,
        "net_wins_by_board": {"10": 4, "11": 0},
        "paired_difference_pp": 50,
        "board_bootstrap_95_pp": [0, 100],
    }
    with pytest.raises(ValueError, match="one completed"):
        summarize(rows[:-1])
    with pytest.raises(ValueError, match="one completed"):
        summarize(rows + [rows[0]])


def test_frozen_checkpoint_matches_declared_arm_and_weights(tmp_path):
    model = SeatGraphPolicy(hidden_size=4)
    weights = parameter_digest(model)
    path = tmp_path / "trial.pt"
    torch.save({"hidden_size": 4, "ssl": True, "model_state": model.state_dict()}, path)
    assert parameter_digest(frozen_model(path, "ssl_on", weights)) == weights
    with pytest.raises(ValueError, match="different weights"):
        frozen_model(path, "ssl_on", "0" * 64)
    with pytest.raises(ValueError, match="training objective"):
        frozen_model(path, "ssl_off", weights)
