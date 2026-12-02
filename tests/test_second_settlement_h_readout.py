"""Prospective board-unit H pilot and confirmation gates on synthetic outcomes."""

from dataclasses import replace

from tools.second_settlement_h_panel import HGameOutcome, panel_schedule


def _synthetic_outcomes(role, wins, *, learned_vp=None, learned_latencies=None):
    rows = []
    for board, seat, arm in panel_schedule(role):
        won = (board, seat, arm) in wins
        vp = 10 if won else 9
        if arm == "learned" and learned_vp is not None:
            vp = learned_vp
        latency = 0.1
        if arm == "learned" and learned_latencies is not None:
            latency = learned_latencies.get((board, seat), 0.1)
        rows.append(
            HGameOutcome(
                board_seed=board,
                focal_seat=seat,
                arm=arm,
                winner=seat if won else (seat + 1) % 4,
                won=won,
                focal_final_vp=vp,
                strongest_opponent_final_vp=9 if won else 10,
                steps=100,
                root_sha256="a" * 64,
                root_public_sha256="b" * 64,
                raw_index=1,
                selected_index=2 if arm == "learned" else 1,
                changed_second_root=arm == "learned",
                selection_seconds=latency,
                resolved=True,
            )
        )
    return tuple(rows)


def test_h_pilot_opens_only_after_both_four_win_gains_vp_and_blind_audit():
    from tools.second_settlement_h_readout import score_h_pilot

    selected = {(board, 0, "learned") for board in range(157650064, 157650068)}
    outcomes = _synthetic_outcomes("H_PILOT", selected)
    audit = {"passed": True, "reviewed_case_count": 64}
    report = score_h_pilot(outcomes, blind_audit=audit)
    assert report["gate"] == "OPEN_H_CONFIRMATION"
    assert report["wins"] == {"raw": 0, "learned": 4, "H": 0}
    assert report["learned_minus_raw_wins"] == 4
    assert report["learned_minus_H_wins"] == 4
    assert report["board_count"] == 16

    h_wins_one = selected | {(157650064, 0, "H")}
    assert (
        score_h_pilot(_synthetic_outcomes("H_PILOT", h_wins_one), blind_audit=audit)["gate"]
        == "STOP_H_PILOT"
    )
    assert score_h_pilot(outcomes, blind_audit=dict(audit, passed=False))["gate"] == "STOP_H_PILOT"
    assert (
        score_h_pilot(_synthetic_outcomes("H_PILOT", selected, learned_vp=8), blind_audit=audit)[
            "gate"
        ]
        == "STOP_H_PILOT"
    )


def test_h_confirmation_requires_practical_both_control_gain_joint_lower_and_latency():
    from tools.second_settlement_h_readout import score_h_confirmation

    all_learned = {
        (board, seat, "learned") for board in range(157650080, 157650176) for seat in range(4)
    }
    outcomes = _synthetic_outcomes("H_CONFIRMATION", all_learned)
    report = score_h_confirmation(outcomes)
    assert report["gate"] == "NOMINATE_MODEL_AND_OPEN_NATIVE"
    assert report["board_count"] == 96
    assert report["wins"] == {"raw": 0, "learned": 384, "H": 0}
    assert report["simultaneous_board_bootstrap_lower"]["raw"] > 0
    assert report["simultaneous_board_bootstrap_lower"]["H"] > 0
    assert report["learned_selection_p95_seconds"] == 0.1

    seven_board_gain = {
        (board, seat, "learned") for board in range(157650080, 157650087) for seat in range(4)
    }
    assert (
        score_h_confirmation(_synthetic_outcomes("H_CONFIRMATION", seven_board_gain))["gate"]
        == "STOP_H_CONFIRMATION"
    )
    too_slow = {(157650080, 0): 2.1}
    assert (
        score_h_confirmation(
            _synthetic_outcomes("H_CONFIRMATION", all_learned, learned_latencies=too_slow)
        )["gate"]
        == "STOP_H_CONFIRMATION"
    )
    many_slow = {(board, seat): 0.3 for board in range(157650080, 157650086) for seat in range(4)}
    assert (
        score_h_confirmation(
            _synthetic_outcomes("H_CONFIRMATION", all_learned, learned_latencies=many_slow)
        )["gate"]
        == "STOP_H_CONFIRMATION"
    )


def test_h_panel_scores_reject_duplicate_or_unresolved_games():
    import pytest

    from tools.second_settlement_h_readout import score_h_pilot

    outcomes = _synthetic_outcomes("H_PILOT", set())
    with pytest.raises(ValueError, match="schedule|duplicate|complete"):
        score_h_pilot(
            outcomes[:-1] + (outcomes[0],), blind_audit={"passed": True, "reviewed_case_count": 64}
        )
    unresolved = outcomes[:-1] + (replace(outcomes[-1], resolved=False),)
    with pytest.raises(ValueError, match="resolved|complete"):
        score_h_pilot(unresolved, blind_audit={"passed": True, "reviewed_case_count": 64})


def test_blind_packet_uses_only_public_roots_and_review_catches_learned_error(
    tmp_path, monkeypatch
):
    from dataclasses import asdict

    from colonist_rl.second_settlement_outcome import public_features
    from tools import second_settlement_h_readout as readout
    from tools.second_settlement_counterfactual import (
        _digest,
        capture_second_root,
        write_exclusive_json,
    )

    root = capture_second_root(7, 3)
    view = root.view
    alternative = root.candidate_indices[1]
    public = asdict(view)
    menu = [asdict(action) for action in view.legal_actions]
    packet = tmp_path / "packet"
    (packet / "run" / "public-roots").mkdir(parents=True)
    schedule = ((7, 3, "raw"), (7, 3, "learned"), (7, 3, "H"))
    monkeypatch.setattr(readout, "panel_schedule", lambda role: schedule)
    manifest_sha = write_exclusive_json(
        packet / "MANIFEST.json",
        {
            "format": "second-settlement-h-panel/1",
            "role": "H_PILOT",
            "schedule": [list(identity) for identity in schedule],
            "planned_games": 3,
        },
    )
    for arm in ("raw", "learned"):
        write_exclusive_json(
            packet / "run" / "public-roots" / f"7-3-{arm}.json",
            {
                "format": "second-settlement-h-public-root/1",
                "board_seed": 7,
                "focal_seat": 3,
                "arm": arm,
                "public_observation": public,
                "public_observation_sha256": _digest(public),
                "ordered_menu_sha256": _digest(menu),
                "candidate_indices": list(root.candidate_indices),
                "candidate_features": [
                    list(public_features(view, view.legal_actions[index]))
                    for index in root.candidate_indices
                ],
                "raw_index": root.raw_index,
                "selected_index": alternative if arm == "learned" else root.raw_index,
                "selection_seconds": 0.1,
            },
        )
    blind_sha = readout.freeze_h_blind_packet(packet, manifest_sha256=manifest_sha)
    assert not (packet / "run" / "RESULT.json").exists()
    assert not (packet / "run" / "games").exists()
    blind = readout.read_verified_json(packet / "H-PILOT-BLIND.json", blind_sha)
    assert len(blind["cases"]) == 1
    case = blind["cases"][0]
    assert not {"arm", "board_seed", "winner", "outcome"} & set(case)
    assert set(case) == {
        "case_token",
        "public_observation",
        "public_observation_sha256",
        "ordered_menu_sha256",
        "options",
    }
    assert set(case["options"].values()) == {root.raw_index, alternative}
    learned_option = next(key for key, index in case["options"].items() if index == alternative)
    review_sha = write_exclusive_json(
        packet / "H-PILOT-AUDIT.json",
        {
            "format": "second-settlement-h-blind-review/1",
            "blind_packet_sha256": blind_sha,
            "reviewer": "synthetic-reviewer",
            "blind_to_outcomes": True,
            "reviews": [
                {
                    "case_token": case["case_token"],
                    "obvious_error_options": [learned_option],
                    "notes": "Synthetic public reasoning found this choice obviously bad.",
                }
            ],
        },
    )
    audit = readout.verify_h_blind_audit(
        packet,
        manifest_sha256=manifest_sha,
        blind_sha256=blind_sha,
        audit_sha256=review_sha,
    )
    assert audit == {"passed": False, "reviewed_case_count": 1, "learned_error_count": 1}
    (packet / "H-PILOT-AUDIT.json").unlink()
    raw_option = next(key for key in ("A", "B") if key != learned_option)
    raw_error_sha = write_exclusive_json(
        packet / "H-PILOT-AUDIT.json",
        {
            "format": "second-settlement-h-blind-review/1",
            "blind_packet_sha256": blind_sha,
            "reviewer": "synthetic-reviewer",
            "blind_to_outcomes": True,
            "reviews": [
                {
                    "case_token": case["case_token"],
                    "obvious_error_options": [raw_option],
                    "notes": "Synthetic public reasoning flags only the baseline option.",
                }
            ],
        },
    )
    assert readout.verify_h_blind_audit(
        packet,
        manifest_sha256=manifest_sha,
        blind_sha256=blind_sha,
        audit_sha256=raw_error_sha,
    ) == {"passed": True, "reviewed_case_count": 1, "learned_error_count": 0}


def test_h_panel_loader_binds_every_game_to_public_root_and_result(tmp_path, monkeypatch):
    import hashlib
    from dataclasses import asdict

    import pytest

    from colonist_rl.second_settlement_outcome import public_features
    from tools import second_settlement_h_panel as panel
    from tools import second_settlement_h_readout as readout
    from tools.second_settlement_counterfactual import (
        _digest,
        capture_second_root,
        write_exclusive_json,
    )

    root = capture_second_root(7, 3)
    view = root.view
    schedule = ((7, 3, "raw"), (7, 3, "learned"), (7, 3, "H"))
    packet = tmp_path / "packet"
    packet.mkdir()
    manifest_sha = write_exclusive_json(
        packet / "MANIFEST.json",
        {
            "format": "second-settlement-h-panel/1",
            "role": "H_PILOT",
            "schedule": [list(identity) for identity in schedule],
            "planned_games": 3,
            "model_sha256": "c" * 64,
            "prior_gate_sha256": "d" * 64,
        },
    )
    monkeypatch.setattr(readout, "panel_schedule", lambda role: schedule)

    def fake_game(board, seat, arm, *, model, deadline, on_public_root):
        selected = root.candidate_indices[1] if arm == "learned" else root.raw_index
        body = asdict(view)
        sha = on_public_root(
            {
                "format": "second-settlement-h-public-root/1",
                "board_seed": board,
                "focal_seat": seat,
                "arm": arm,
                "public_observation": body,
                "public_observation_sha256": _digest(body),
                "ordered_menu_sha256": _digest([asdict(action) for action in view.legal_actions]),
                "candidate_indices": list(root.candidate_indices),
                "candidate_features": [
                    list(public_features(view, view.legal_actions[index]))
                    for index in root.candidate_indices
                ],
                "raw_index": root.raw_index,
                "selected_index": selected,
                "selection_seconds": 0.1,
            }
        )
        return HGameOutcome(
            board,
            seat,
            arm,
            seat,
            True,
            10,
            8,
            100,
            sha,
            _digest(body),
            root.raw_index,
            selected,
            arm == "learned",
            0.1,
            True,
        )

    monkeypatch.setattr(panel, "run_h_game", fake_game)
    panel.run_panel_journals(
        packet / "run",
        role="H_PILOT",
        schedule=schedule,
        model=None,
        manifest_sha256=manifest_sha,
        deadline_seconds=3600,
        model_sha256="c" * 64,
        prior_gate_sha256="d" * 64,
    )
    result_sha = hashlib.sha256((packet / "run" / "RESULT.json").read_bytes()).hexdigest()
    outcomes = readout.load_verified_h_panel(
        packet, manifest_sha256=manifest_sha, result_sha256=result_sha
    )
    assert len(outcomes) == 3
    assert [row.arm for row in outcomes] == ["raw", "learned", "H"]
    assert outcomes[0].root_public_sha256 == outcomes[1].root_public_sha256

    (packet / "run" / "games" / "7-3-raw.json").write_text("{}")
    with pytest.raises(ValueError, match="SHA-256"):
        readout.load_verified_h_panel(
            packet, manifest_sha256=manifest_sha, result_sha256=result_sha
        )


def test_h_public_root_rejects_hidden_or_unexpected_fields(tmp_path):
    import json
    from dataclasses import asdict

    import pytest

    from colonist_rl.second_settlement_outcome import public_features
    from tools.second_settlement_counterfactual import _digest, capture_second_root
    from tools.second_settlement_h_readout import _read_public_root

    root = capture_second_root(7, 3)
    view = root.view
    body = asdict(view)
    path = tmp_path / "root.json"
    path.write_text(
        json.dumps(
            {
                "format": "second-settlement-h-public-root/1",
                "board_seed": 7,
                "focal_seat": 3,
                "arm": "learned",
                "public_observation": body,
                "public_observation_sha256": _digest(body),
                "ordered_menu_sha256": _digest([asdict(action) for action in view.legal_actions]),
                "candidate_indices": list(root.candidate_indices),
                "candidate_features": [
                    list(public_features(view, view.legal_actions[index]))
                    for index in root.candidate_indices
                ],
                "raw_index": root.raw_index,
                "selected_index": root.candidate_indices[1],
                "selection_seconds": 0.1,
                "development_listdeck": ["VICTORY_POINT"],
            }
        )
    )
    with pytest.raises(ValueError, match="public root|unexpected"):
        _read_public_root(path, 7, 3, "learned")


def test_h_score_cli_seals_exact_source_model_result_and_blind_receipts(tmp_path, monkeypatch):
    import json

    from tools import score_second_settlement_h_panel as cli
    from tools.second_settlement_counterfactual import write_exclusive_json

    packet = tmp_path / "pilot"
    packet.mkdir()
    commit, tree, model_sha = "a" * 40, "b" * 40, "c" * 64
    source_files = {"tools/second_settlement_h_readout.py": "d" * 64}
    manifest_sha = write_exclusive_json(
        packet / "MANIFEST.json",
        {
            "format": "second-settlement-h-panel/1",
            "role": "H_PILOT",
            "source_commit": commit,
            "source_tree": tree,
            "source_files_sha256": source_files,
            "model_sha256": model_sha,
            "fit_readout_sha256": "e" * 64,
            "prior_gate_sha256": "f" * 64,
            "label_validation_readout_sha256": "f" * 64,
        },
    )
    wins = {(board, 0, "learned") for board in range(157650064, 157650068)}
    monkeypatch.setattr(cli, "_source_identity", lambda: (commit, tree, source_files))
    monkeypatch.setattr(
        cli,
        "load_verified_h_panel",
        lambda *args, **kwargs: _synthetic_outcomes("H_PILOT", wins),
    )
    monkeypatch.setattr(
        cli,
        "verify_h_blind_audit",
        lambda *args, **kwargs: {
            "passed": True,
            "reviewed_case_count": 64,
            "learned_error_count": 0,
        },
    )
    assert (
        cli.main(
            [
                "score",
                "--packet",
                str(packet),
                "--manifest-sha256",
                manifest_sha,
                "--result-sha256",
                "1" * 64,
                "--blind-sha256",
                "2" * 64,
                "--audit-sha256",
                "3" * 64,
            ]
        )
        == 0
    )
    report = json.loads((packet / "H-PILOT-READOUT.json").read_text())
    assert report["gate"] == "OPEN_H_CONFIRMATION"
    assert report["model_sha256"] == model_sha
    assert report["runner_result_sha256"] == "1" * 64
    assert report["blind_packet_sha256"] == "2" * 64
    assert report["blind_audit_sha256"] == "3" * 64
    assert report["score_source_commit"] == commit
    assert report["label_validation_readout_sha256"] == "f" * 64
