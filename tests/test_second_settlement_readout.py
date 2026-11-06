"""Board-unit outcome readout for frozen second-settlement data."""


def test_headroom_counts_roots_and_distinct_boards():
    from tools.second_settlement_readout import OpeningCaseData, headroom

    cases = (
        OpeningCaseData(
            1,
            0,
            (0, 1),
            (10, 11),
            ((0.0,), (1.0,)),
            ((False,) * 4, (True, False, False, False)),
            ((0.0,) * 4,) * 2,
        ),
        OpeningCaseData(
            1, 1, (0, 1), (10, 11), ((0.0,), (1.0,)), ((True,) * 4, (True,) * 4), ((0.0,) * 4,) * 2
        ),
        OpeningCaseData(
            2,
            0,
            (0, 1),
            (10, 11),
            ((0.0,), (1.0,)),
            ((False,) * 4, (False, False, False, True)),
            ((0.0,) * 4,) * 2,
        ),
    )
    assert headroom(cases) == {"roots": 2, "boards": 2, "total_roots": 3}


def test_shuffled_labels_preserve_each_worlds_outcome_multiset():
    from tools.second_settlement_readout import OpeningCaseData, shuffled_case_labels

    case = OpeningCaseData(
        5,
        2,
        (0, 1, 2),
        (10, 11, 12),
        ((0.0,), (1.0,), (2.0,)),
        ((False, True), (True, False), (True, True)),
        ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0)),
    )
    shuffled = shuffled_case_labels(case, seed=20261106)
    assert shuffled == shuffled_case_labels(case, seed=20261106)
    assert shuffled.features == case.features
    for slot in range(2):
        assert sorted(row[slot] for row in shuffled.wins) == sorted(row[slot] for row in case.wins)
        assert sorted(row[slot] for row in shuffled.margins) == sorted(
            row[slot] for row in case.margins
        )


def test_board_level_fit_and_leave_one_board_out_use_matched_contrasts():
    from tools.second_settlement_readout import (
        OpeningCaseData,
        fit_pairwise_model,
        leave_one_board_out,
    )

    cases = tuple(
        OpeningCaseData(
            board,
            0,
            (0, 1),
            (10, 11),
            ((0.0,), (1.0,)),
            ((False,) * 4, (True,) * 4),
            ((0.0,) * 4, (2.0,) * 4),
        )
        for board in (1, 2, 3, 4)
    )
    model = fit_pairwise_model(cases, regularization=10)
    assert model.score((1.0,))[0] > model.score((0.0,))[0]
    result = leave_one_board_out(cases, regularization=10)
    assert result["board_count"] == 4
    assert result["changed_roots"] == 4
    assert result["paired_net_wins"] == 16
    assert result["board_mean_win_delta"] == 1.0


def test_verified_loader_rejects_tampered_or_missing_games(tmp_path, monkeypatch):
    import hashlib
    import json

    import pytest

    from tools import second_settlement_role as role
    from tools.second_settlement_counterfactual import OpeningOutcome
    from tools.second_settlement_readout import load_verified_packet

    packet = tmp_path / "packet"
    manifest_sha = role.freeze_cases(
        packet,
        schedule=((7, 3),),
        role="TRAIN_FEASIBILITY",
        world_count=4,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    cases = role.verify_frozen_cases(
        packet,
        expected_manifest_sha256=manifest_sha,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    raw_index = cases[0][0].raw_index

    class World:
        def __init__(self, slot):
            self.slot = slot

    monkeypatch.setattr(role, "sample_root_world", lambda *_a, **k: World(k["slot"]))

    def fake_game(_root, world, index, *, deadline):
        won = index != raw_index
        return OpeningOutcome(
            world.slot, index, won, 10 if won else 8, 9, 3 if won else 0, 123, True
        )

    monkeypatch.setattr(role, "run_candidate_world", fake_game)
    role.run_verified_cases(
        packet / "run",
        cases=cases,
        role="TRAIN_FEASIBILITY",
        manifest_sha256=manifest_sha,
        deadline_seconds=900,
    )
    result_sha = hashlib.sha256((packet / "run" / "RESULT.json").read_bytes()).hexdigest()
    loaded = load_verified_packet(packet, manifest_sha256=manifest_sha, result_sha256=result_sha)
    assert len(loaded) == 1
    assert loaded[0].wins[0] == (False,) * 4
    assert all(row == (True,) * 4 for row in loaded[0].wins[1:])
    assert loaded[0].margins[0] == (-1.0,) * 4
    first = json.loads((packet / "run" / "RESULT.json").read_text())["games"][0]["path"]
    (packet / "run" / first).write_text('{"tampered":true}')
    with pytest.raises(ValueError, match="SHA-256"):
        load_verified_packet(packet, manifest_sha256=manifest_sha, result_sha256=result_sha)


def test_feasibility_gate_uses_board_unit_and_h_production_control():
    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS
    from tools.second_settlement_readout import OpeningCaseData, feasibility_readout

    def feature(x):
        row = [0.0] * len(FEATURE_COLUMNS)
        row[0] = x
        return tuple(row)

    cases = tuple(
        OpeningCaseData(
            board,
            seat,
            (0, 1, 2, 3, 4),
            (10, 11, 12, 13, 14),
            tuple(feature(x) for x in (0, 1, -1, -2, -3)),
            ((False,) * 4, (True,) * 4, (False,) * 4, (False,) * 4, (False,) * 4),
            ((-1.0,) * 4, (1.0,) * 4, (-1.0,) * 4, (-1.0,) * 4, (-1.0,) * 4),
        )
        for board in range(8)
        for seat in range(4)
    )
    report = feasibility_readout(cases)
    assert report["headroom"] == {"roots": 32, "boards": 8, "total_roots": 32}
    assert report["gate"] == "CONTINUE_NORMAL"
    assert report["leave_one_board_out"]["paired_net_wins"] == 128
    assert report["fixed_h_production_control"]["paired_net_wins"] == 0
    assert report["independent_unit"] == "logical_board"


def test_readout_command_writes_source_bound_report_exclusively(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import report_second_settlement_feasibility as command

    monkeypatch.setattr(command, "ROOT", tmp_path)
    monkeypatch.setattr(command, "_git", lambda *args: "" if args[0] == "status" else "a" * 40)
    monkeypatch.setattr(command, "load_verified_packet", lambda *_a, **_k: ("case",))
    monkeypatch.setattr(
        command,
        "feasibility_readout",
        lambda _cases: {
            "gate": "STOP_NO_HEADROOM",
            "headroom": {"roots": 0, "boards": 0, "total_roots": 1},
            "leave_one_board_out": {"changed_roots": 0, "paired_net_wins": 0},
        },
    )
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "second_settlement_readout.py").write_text("source")
    (tmp_path / "runs").mkdir()
    output = tmp_path / "runs" / "readout.json"
    args = (
        "--packet",
        str(tmp_path / "packet"),
        "--manifest-sha256",
        "b" * 64,
        "--result-sha256",
        "c" * 64,
        "--output",
        str(output),
    )
    assert command.main(list(args)) == 0
    report = json.loads(output.read_text())
    assert report["gate"] == "STOP_NO_HEADROOM"
    assert report["packet_manifest_sha256"] == "b" * 64
    assert report["runner_result_sha256"] == "c" * 64
    assert report["readout_source_commit"] == "a" * 40
    with pytest.raises(FileExistsError):
        command.main(list(args))
