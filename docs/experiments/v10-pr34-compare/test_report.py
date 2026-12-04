import pytest
from report import paired, sign_flip


def games(boards, won):
    return [
        [
            {
                "board_seed": board,
                "seat": seat,
                "terminated": True,
                "truncated": False,
                "won": won(board, seat),
            }
            for seat in range(4)
        ]
        for board in boards
    ]


def test_all_rotations_on_one_board_share_an_exact_sign():
    boards = list(range(6))
    new = games(boards, lambda b, s: s == 0)
    old = games(boards, lambda b, s: False)
    record = paired([(new, old)])
    assert record["assignments"] == 24
    assert (record["gained"], record["lost"]) == (6, 0)
    assert record["difference_pp"] == 25
    assert record["board_bootstrap_95_pp"] == [25, 25]
    assert record["board_sign_flip_p"] == 2 / 2**6
    assert sign_flip([0] * 6) == 1
    assert sign_flip([1, 1, -1]) == 1


def test_incomplete_pair_suppresses_gain_and_shifted_seat_is_rejected():
    boards = [4]
    first = games(boards, lambda b, s: True)
    second = games(boards, lambda b, s: False)
    first[0][0]["won"] = None
    assert paired([(first, second)]) == {"assignments": 4, "unresolved": 1}
    second[0][0]["seat"] = 1
    with pytest.raises(ValueError, match="Mismatched seat"):
        paired([(first, second)])
