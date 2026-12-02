"""Postcapture review packet must not reveal arm choices or arm scores."""

import importlib.util
import json
from pathlib import Path

from test_public_round_forecast import _bank_trade_view

from colonist_rl.adapters.observation_io import observation_to_dict


def _packet_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "make_public_round_judge_packet.py"
    spec = importlib.util.spec_from_file_location("make_public_round_judge_packet", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_packet_exposes_only_public_before_and_opaque_id():
    module = _packet_module()
    before = observation_to_dict(_bank_trade_view())
    row = {
        "capture_index": 3,
        "before": before,
        "static_action": {"kind": "END_TURN"},
        "forecast_action": {"kind": "MARITIME_TRADE"},
        "static_diagnostics": {"score": 11},
        "forecast_diagnostics": {"probability": 0.7},
        "winner": 0,
    }
    packet = module.build_judge_packet([row], "a" * 64)
    assert packet["cases"][0]["before"] == before
    assert len(packet["cases"][0]["id"]) == 16
    encoded = json.dumps(packet)
    for secret in ("static_action", "forecast_action", "diagnostics", "probability", "winner"):
        assert secret not in encoded
