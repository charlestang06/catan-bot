"""The blind review must be sealed before forecast choices are joined to it."""

import hashlib
import json
import runpy
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from test_public_round_forecast import _bank_trade_view

from colonist_rl.adapters.observation_io import observation_to_dict


def _write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _synthetic_probe(tmp_path, *, harmful=(), immediate=()):
    view = replace(_bank_trade_view(), robber_tile=0)
    before = observation_to_dict(view)
    selection = [{
        "capture_index": 0,
        "before": before,
        "forecast_root_index": 1,
        "forecast_action": asdict(view.legal_actions[1]),
        "static_root_index": 0,
        "changed": True,
    }]
    selection_path = tmp_path / "selection-first12-root-only.json"
    _write_json(selection_path, selection)
    selection_sha = _sha(selection_path)
    _write_json(tmp_path / "probe-summary.json", {
        "artifact_sha256": {selection_path.name: selection_sha},
    })
    case_id = hashlib.sha256(json.dumps(
        [selection_sha, 0, before], sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()[:16]
    packet_path = tmp_path / "judge-packet.json"
    _write_json(packet_path, {
        "role": "choice_blind_public_review",
        "selection_sha256": selection_sha,
        "case_count": 1,
        "cases": [{"id": case_id, "before": before}],
    })
    cards_path = tmp_path / "judge-cards.md"
    cards_path.write_text("# Public menu\n")
    review_path = tmp_path / "judge-review-prejoin.json"
    _write_json(review_path, {
        "packet_sha256": _sha(packet_path),
        "cards_sha256": _sha(cards_path),
        "cases": [{
            "id": case_id,
            "clearly_harmful_root_indices": list(harmful),
            "immediate_win_root_indices": list(immediate),
            "rationale": "Public-only synthetic judgment.",
        }],
    })
    return review_path


def test_v3_review_join_flags_only_selected_harm_or_missed_immediate_win(tmp_path):
    script = runpy.run_path(str(
        Path(__file__).resolve().parents[1] / "scripts/public_round_v3_review_join.py"
    ))
    review_path = _synthetic_probe(tmp_path)
    safe = script["join_review"](tmp_path, review_path)
    assert safe["gate_pass"] is True
    assert safe["cases"][0]["forecast_root_index"] == 1

    _synthetic_probe(tmp_path, harmful=(1,))
    harmful = script["join_review"](tmp_path, review_path)
    assert harmful["gate_pass"] is False
    assert harmful["cases"][0]["selected_clearly_harmful"] is True

    _synthetic_probe(tmp_path, immediate=(0,))
    missed = script["join_review"](tmp_path, review_path)
    assert missed["gate_pass"] is False
    assert missed["cases"][0]["missed_immediate_win"] is True


def test_v3_review_join_rejects_unsealed_packet_hash(tmp_path):
    script = runpy.run_path(str(
        Path(__file__).resolve().parents[1] / "scripts/public_round_v3_review_join.py"
    ))
    review_path = _synthetic_probe(tmp_path)
    review = json.loads(review_path.read_text())
    review["packet_sha256"] = "0" * 64
    _write_json(review_path, review)
    with pytest.raises(ValueError, match="packet hash"):
        script["join_review"](tmp_path, review_path)
