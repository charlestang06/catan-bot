import pytest

from tools.race_teacher_study import ARMS, summarize


def _rows(seeds, counts):
    return [
        {
            "arm": arm,
            "board_seed": seed,
            "seat": seat,
            "won": 4 * offset + seat < counts[arm],
            "victory_points": 7,
            "terminated": True,
            "truncated": False,
        }
        for arm in ARMS
        for offset, seed in enumerate(seeds)
        for seat in range(4)
    ]


def test_teacher_pilot_needs_four_more_wins_than_both_controls():
    seeds = tuple(range(12))
    counts = {"teacher": 16, "raw": 12, "heuristic": 11}
    assert summarize("pilot", seeds, _rows(seeds, counts))["win_gate"]
    counts["heuristic"] = 13
    assert not summarize("pilot", seeds, _rows(seeds, counts))["win_gate"]


def test_incomplete_or_truncated_panel_has_no_win_gate():
    seeds = tuple(range(12))
    rows = _rows(seeds, {"teacher": 48, "raw": 0, "heuristic": 0})
    with pytest.raises(ValueError, match="complete"):
        summarize("pilot", seeds, rows[:-1])
    rows[-1].update(terminated=False, truncated=True, won=None)
    with pytest.raises(ValueError, match="resolved"):
        summarize("pilot", seeds, rows)
