"""Regression coverage for the common-table ranking and provenance checks."""

import sys
from itertools import permutations
from pathlib import Path

import pytest

EXPERIMENT = Path(__file__).resolve().parents[1] / "docs/experiments/catan-and-ai"


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.syspath_prepend(str(EXPERIMENT))
    import read_mixed

    manifests, reports = {}, {}
    for index, lineup in enumerate(permutations(("v11", "v89w", "catanrl"))):
        run = Path(str(index))
        boards = [2 * index, 2 * index + 1]
        manifests[run / "manifest.json"] = {
            "identity": {"source": "frozen"},
            "spec": {
                "role": "confirmation",
                "max_game_steps": 4000,
                "market_rules": "counteroffers-v1",
                "clockwise_trade_replies": True,
                "arms": {"v12": "v12"},
                "reference": "v12",
                "opponent_lineup": lineup,
                "boards": boards,
            },
        }
        reports[run] = {
            "artifacts": {},
            "games": {
                f"v12/{board}": [
                    {"seat": seat, "winner": seat, "terminated": True, "truncated": False, "won": True}
                    for seat in range(4)
                ]
                for board in boards
            },
        }
    monkeypatch.setattr(read_mixed, "read", manifests.__getitem__)
    monkeypatch.setattr(read_mixed, "report", lambda run, _cache: reports[run])
    return sys.modules["read_mixed"], manifests, reports


def test_ranking_keeps_receipts_and_suppresses_unresolved_leader(panel):
    read_mixed, _, reports = panel
    score = read_mixed.score(list(reports), Path("unused"))
    assert score["sole_leader"] == "v12"
    assert score["wins"]["v12"] == 48
    assert len(score["receipts"]) == 6

    reports[Path("0")]["games"]["v12/0"][0].update(winner=None, terminated=False, truncated=True)
    score = read_mixed.score(list(reports), Path("unused"))
    assert score["unresolved"] == 1
    assert score["sole_leader"] is None


def test_ranking_rejects_mixed_runtime_identity(panel):
    read_mixed, manifests, reports = panel
    manifests[Path("4/manifest.json")]["identity"] = {"source": "different"}
    with pytest.raises(ValueError, match="different runtimes"):
        read_mixed.score(list(reports), Path("unused"))
