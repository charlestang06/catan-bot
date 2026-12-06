"""Check first-party prior protocol and cleanup using the repository's existing public fixture."""

import base64
import io
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.neural_policy import prior


def public_view():
    fixture = Path(__file__).parent / "fixtures/public_direct_settlement_win.json"
    return view_from_dict(json.loads(fixture.read_bytes())["observation"])


def test_prior_sends_the_board_on_first_request_and_after_recovery():
    obs = replace(public_view(), development_cards_remaining=12)
    cfg = SimpleNamespace(
        native=Path("/example"), dotnet="dotnet", assembly="prior.dll", model="weights"
    )
    instance = prior.NeuralPrior(cfg)
    reply = {
        "scores": [1.0] * len(obs.legal_actions),
        "query": base64.b64encode(np.zeros(1216, dtype="<f4")).decode(),
        "wins": [0.25] * 4,
    }
    with patch.object(prior.subprocess, "Popen") as spawn, patch.object(prior, "_reply") as read:
        process = spawn.return_value
        process.stdin = io.BytesIO()
        read.side_effect = [reply, reply, {**reply, "scores": []}]
        assert instance.forward(obs)[1].shape == (1216,)
        assert instance.logits(obs).shape == (len(obs.legal_actions),)
        sent = [json.loads(packet) for packet in process.stdin.getvalue().splitlines()]
        assert "board" in sent[0] and "board" not in sent[1]
        assert sent[0]["state"] == sent[1]["state"]
        with pytest.raises(ValueError, match="shape"):
            instance.forward(obs)
        process.wait.assert_called_once()
        process.stdin = io.BytesIO()
        read.side_effect = [reply]
        instance.forward(obs)
        assert "board" in json.loads(process.stdin.getvalue())
        instance.close()
        instance.close()
        assert spawn.call_count == 2


def test_installed_bridge_directory_binds_its_complete_contents(tmp_path):
    from hashlib import sha256

    staging = tmp_path / "staging"
    staging.mkdir()
    files = dict.fromkeys(prior._BRIDGE_FILES, sha256(b"original").hexdigest())
    for name in files:
        (staging / name).write_bytes(b"original")
    frozen = tmp_path / sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    staging.rename(frozen)
    assert prior._bridge_hashes(frozen) == files
    (frozen / "Common.dll").write_bytes(b"changed")
    with pytest.raises(ValueError, match="installed content digest"):
        prior._bridge_hashes(frozen)


def test_legacy_midgame_without_public_deck_count_fails_before_native_start():
    obs = public_view()
    assert obs.development_cards_remaining is None
    with patch.object(prior.subprocess, "Popen") as spawn:
        with pytest.raises(ValueError, match="development_cards_remaining"):
            prior.NeuralPrior(None).forward(obs)
        spawn.assert_not_called()
