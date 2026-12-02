"""The reusable checker certifies exact public routes, not strategic choices."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

import colonist_rl.simulator as simulator_module
from tools.public_fact_replay import audit_case, build_report, canonical_sha256

CHECKOUT = Path(__file__).resolve().parents[1]
REPLAY_TOOL = CHECKOUT / "tools" / "public_fact_replay.py"
FIXTURE = Path(__file__).with_name("fixtures") / "public-fact-replay-compact.json"
FIXTURE_SHA256 = "05a4ebd3d1e0c7039c94040f21ad77dc012df3126c8c160102254f69c7a53ca6"


@pytest.fixture(scope="module")
def replay_input(tmp_path_factory):
    # Preserve the recorded case and bind the test packet to this checkout.
    original = FIXTURE.read_bytes()
    assert hashlib.sha256(original).hexdigest() == FIXTURE_SHA256
    packet = json.loads(original)
    packet["source_files_sha256"] = {
        name: hashlib.sha256((CHECKOUT / "src" / "colonist_rl" / name).read_bytes()).hexdigest()
        for name in packet["source_files_sha256"]
    }
    encoded = json.dumps(packet).encode()
    path = tmp_path_factory.mktemp("public-fact-replay") / FIXTURE.name
    path.write_bytes(encoded)
    return path, hashlib.sha256(encoded).hexdigest()


def _run_cli(*args):
    return subprocess.run(
        [sys.executable, str(REPLAY_TOOL), *args],
        cwd=CHECKOUT,
        capture_output=True,
        text=True,
        check=False,
    )


def _write_report(replay_input, output):
    path, digest = replay_input
    return _run_cli(
        "--input", str(path), "--expected-sha256", digest, "--output", str(output), "--write"
    )


def test_structured_trade_trade_settlement_route_replays_from_own_menus(replay_input):
    report = build_report(*replay_input)
    current_head = subprocess.check_output(
        ["git", "-C", str(CHECKOUT), "rev-parse", "HEAD"], text=True
    ).strip()
    assert report["identity"]["source_head"] == current_head
    assert (
        report["identity"]["source_files_sha256"]
        == json.loads(replay_input[0].read_bytes())["source_files_sha256"]
    )
    assert report["summary"]["status_counts"] == {"engine_verified": 1}
    assert report["summary"]["exact_root_menu_equal_count"] == 1
    case = report["cases"][0]
    assert case["exact_root_menu_equal"] is True
    assert case["root_step"]["resource_accounting_equal"] is True
    assert case["root_step"]["piece_and_card_accounting_equal"] is True
    assert case["root_step"]["hand_delta"] == [0, 0, 0, 1, -4]
    claim = case["explicit_claim_checks"][0]
    assert claim["status"] == "engine_verified"
    branch = claim["branches"][0]
    assert branch["all_followups_replayed"] is True
    assert [step["action"]["kind"] for step in branch["followup_steps"]] == [
        "MARITIME_TRADE",
        "BUILD_SETTLEMENT",
    ]
    assert branch["followup_steps"][0]["exact_action_match_count"] == 1
    assert branch["followup_steps"][0]["resource_premise"]["independently_proven"]
    assert branch["followup_steps"][0]["hand_delta"] == [1, -4, 0, 0, 0]
    assert branch["followup_steps"][1]["hand_delta"] == [-1, -1, -1, -1, 0]
    assert branch["followup_steps"][1]["public_vp_delta"] == 1
    assert branch["checks"]["public_vp_gain_from_before_root"] == 1


def test_identity_command_emits_runtime_binding_without_an_input_packet(replay_input):
    result = _run_cli("--identity")
    assert result.returncode == 0, result.stderr
    identity = json.loads(result.stdout)
    packet = json.loads(replay_input[0].read_bytes())
    assert identity["resource_order"] == ["WOOD", "BRICK", "SHEEP", "WHEAT", "ORE"]
    assert identity["engine"] == packet["engine"]
    assert identity["source_files_sha256"] == packet["source_files_sha256"]
    assert identity["source_head"] == subprocess.check_output(
        ["git", "-C", str(CHECKOUT), "rev-parse", "HEAD"], text=True
    ).strip()


def test_changed_full_current_menu_blocks_a_route_even_with_new_hashes():
    case = json.loads(FIXTURE.read_bytes())["cases"][0]
    menu = case["before"]["observation"]["legal_actions"]
    menu.append(copy.deepcopy(menu[-1]))
    case["observation_sha256"] = canonical_sha256(case["before"])
    case["menu_sha256"] = canonical_sha256(menu)
    result = audit_case(case)
    assert result["status"] == "unverified"
    assert result["exact_root_menu_equal"] is False
    assert result["root_step"] is None


def test_later_trade_must_be_legal_in_its_own_post_root_menu():
    case = json.loads(FIXTURE.read_bytes())["cases"][0]
    case["projected_steps"][1] = copy.deepcopy(case["projected_steps"][0])
    result = audit_case(case)
    assert result["status"] == "contradicted"
    step = result["explicit_claim_checks"][0]["branches"][0]["followup_steps"][0]
    assert step["exact_action_match_count"] == 0


def test_wrong_digest_or_source_file_binding_stops_before_route_replay(tmp_path, replay_input):
    path, _ = replay_input
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        build_report(path, "0" * 64)

    packet = json.loads(path.read_bytes())
    packet["source_files_sha256"]["simulator.py"] = "0" * 64
    changed = tmp_path / "changed-source.json"
    changed.write_text(json.dumps(packet, sort_keys=True))
    digest = hashlib.sha256(changed.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="source file hashes differ"):
        build_report(changed, digest)


def test_preloaded_simulator_from_another_checkout_is_rejected(monkeypatch, replay_input):
    monkeypatch.setattr(simulator_module, "__file__", "/tmp/other-checkout/simulator.py")
    with pytest.raises(RuntimeError, match="imported simulator.py"):
        build_report(*replay_input)


def test_cli_write_is_idempotent_and_never_replaces_a_changed_report(tmp_path, replay_input):
    output = tmp_path / "route-report.json"
    first = _write_report(replay_input, output)
    assert first.returncode == 0, first.stderr
    first_bytes = output.read_bytes()
    second = _write_report(replay_input, output)
    assert second.returncode == 0, second.stderr
    assert output.read_bytes() == first_bytes

    output.write_text('{"bad":true}\n')
    changed_bytes = output.read_bytes()
    third = _write_report(replay_input, output)
    assert third.returncode != 0
    assert "existing report differs" in third.stderr
    assert output.read_bytes() == changed_bytes


def test_cli_rejects_byte_changed_report_even_when_json_is_equal(tmp_path, replay_input):
    output = tmp_path / "route-report.json"
    first = _write_report(replay_input, output)
    assert first.returncode == 0, first.stderr
    output.write_bytes(output.read_bytes() + b"\n")
    altered = output.read_bytes()
    second = _write_report(replay_input, output)
    assert second.returncode != 0
    assert "existing report differs" in second.stderr
    assert output.read_bytes() == altered


def test_cli_rejects_symlinked_report_output(tmp_path, replay_input):
    real_output = tmp_path / "real-report.json"
    link_output = tmp_path / "linked-report.json"
    first = _write_report(replay_input, real_output)
    assert first.returncode == 0, first.stderr
    link_output.symlink_to(real_output)
    second = _write_report(replay_input, link_output)
    assert second.returncode != 0
    assert "symbolic link" in second.stderr
