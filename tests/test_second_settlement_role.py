"""Frozen opening-role packet and journal boundary tests."""


def test_case_freeze_is_exclusive_and_replays_exact_public_roots(tmp_path):
    import pytest

    from tools.second_settlement_role import freeze_cases, verify_frozen_cases

    output = tmp_path / "opening-role"
    manifest_sha = freeze_cases(
        output,
        schedule=((7, 3),),
        role="TRAIN_FEASIBILITY",
        world_count=4,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    cases = verify_frozen_cases(
        output,
        expected_manifest_sha256=manifest_sha,
        source_commit="a" * 40,
        source_tree="b" * 40,
        clearance_sha256="c" * 64,
    )
    assert len(cases) == 1
    root, receipt = cases[0]
    assert (root.board_seed, root.focal_seat) == (7, 3)
    assert receipt["public_observation_sha256"]
    with pytest.raises(FileExistsError):
        freeze_cases(
            output,
            schedule=((7, 3),),
            role="TRAIN_FEASIBILITY",
            world_count=4,
            source_commit="a" * 40,
            source_tree="b" * 40,
            clearance_sha256="c" * 64,
        )
    (output / "cases" / "7-3.json").write_text('{"tampered":true}')
    with pytest.raises(ValueError, match="SHA-256"):
        verify_frozen_cases(
            output,
            expected_manifest_sha256=manifest_sha,
            source_commit="a" * 40,
            source_tree="b" * 40,
            clearance_sha256="c" * 64,
        )


def test_outcome_journal_is_complete_and_exclusive(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import second_settlement_role as role
    from tools.second_settlement_counterfactual import (
        OpeningOutcome,
        capture_second_root,
        freeze_case_receipt,
    )

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)

    class World:
        def __init__(self, slot):
            self.slot = slot

    monkeypatch.setattr(role, "sample_root_world", lambda *_a, **kwargs: World(kwargs["slot"]))

    def fake_game(_root, world, index, *, deadline):
        assert deadline > 0
        return OpeningOutcome(world.slot, index, True, 8, 9, 3, 123, True)

    monkeypatch.setattr(role, "run_candidate_world", fake_game)
    output = tmp_path / "run"
    result = role.run_verified_cases(
        output,
        cases=[(root, receipt)],
        role="TRAIN_FEASIBILITY",
        manifest_sha256="d" * 64,
        deadline_seconds=900,
    )
    assert result["completed_games"] == len(root.candidate_indices) * 4
    assert len(result["games"]) == result["completed_games"]
    assert len({row["path"] for row in result["games"]}) == result["completed_games"]
    assert json.loads((output / "RESULT.json").read_text())["completed_games"] == 20
    with pytest.raises(FileExistsError):
        role.run_verified_cases(
            output,
            cases=[(root, receipt)],
            role="TRAIN_FEASIBILITY",
            manifest_sha256="d" * 64,
            deadline_seconds=900,
        )


def test_failed_outcome_keeps_prior_journals(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import second_settlement_role as role
    from tools.second_settlement_counterfactual import (
        OpeningOutcome,
        capture_second_root,
        freeze_case_receipt,
    )

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="TRAIN_FEASIBILITY", world_count=4)
    monkeypatch.setattr(role, "sample_root_world", lambda *_a, **_k: object())
    calls = 0

    def fake_game(_root, _world, index, *, deadline):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise TimeoutError("synthetic deadline")
        return OpeningOutcome(0, index, True, 10, 8, 3, 123, True)

    monkeypatch.setattr(role, "run_candidate_world", fake_game)
    output = tmp_path / "failed"
    with pytest.raises(TimeoutError, match="synthetic deadline"):
        role.run_verified_cases(
            output,
            cases=[(root, receipt)],
            role="TRAIN_FEASIBILITY",
            manifest_sha256="d" * 64,
            deadline_seconds=900,
        )
    failure = json.loads((output / "FAILED.json").read_text())
    assert failure["completed_games"] == 1
    assert failure["exception_type"] == "TimeoutError"
    assert len(list((output / "games").glob("*.json"))) == 1
    assert not (output / "RESULT.json").exists()


def test_label_validation_run_binds_choices_before_any_outcome(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import second_settlement_role as role
    from tools.second_settlement_counterfactual import (
        OpeningOutcome,
        capture_second_root,
        freeze_case_receipt,
    )

    root = capture_second_root(7, 3)
    receipt = freeze_case_receipt(root, role="LABEL_VALIDATION", world_count=8)
    calls = []
    monkeypatch.setattr(role, "sample_root_world", lambda *_a, **kw: kw["slot"])

    def game(_root, slot, index, *, deadline):
        calls.append((slot, index))
        return OpeningOutcome(slot, index, True, 10, 8, 3, 123, True)

    monkeypatch.setattr(role, "run_candidate_world", game)
    kwargs = {
        "cases": [(root, receipt)],
        "role": "LABEL_VALIDATION",
        "manifest_sha256": "d" * 64,
        "deadline_seconds": 3600,
    }
    with pytest.raises(ValueError, match="choices"):
        role.run_verified_cases(tmp_path / "missing", **kwargs)
    with pytest.raises(ValueError, match="choices"):
        role.run_verified_cases(tmp_path / "invalid", choices_sha256="invalid", **kwargs)
    assert calls == []
    assert not (tmp_path / "missing").exists()
    assert not (tmp_path / "invalid").exists()
    result = role.run_verified_cases(tmp_path / "valid", choices_sha256="e" * 64, **kwargs)
    assert result["completed_games"] == 40
    assert (
        json.loads((tmp_path / "valid" / "RUN-INTENT.json").read_text())["choices_sha256"]
        == "e" * 64
    )
    with pytest.raises(ValueError, match="choices"):
        role.run_verified_cases(
            tmp_path / "wrong-role",
            cases=[(root, receipt)],
            role="TRAIN_FIT",
            manifest_sha256="d" * 64,
            deadline_seconds=3600,
            choices_sha256="e" * 64,
        )


def test_feasibility_launcher_rejects_dirty_or_changed_source(tmp_path, monkeypatch):
    import subprocess

    import pytest

    from tools import run_second_settlement_feasibility as launcher

    copied = (
        "src/colonist_rl/public_turn_planner.py",
        "src/colonist_rl/opponents.py",
    )
    for relative in copied:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(
            subprocess.check_output(
                ("git", "show", f"9ea4d3b2:{relative}"), cwd=launcher.ROOT
            )
        )
    for args in (
        ("init", "-q"),
        ("config", "user.name", "Synthetic Test"),
        ("config", "user.email", "test@example.invalid"),
        ("add", "."),
        ("commit", "-qm", "fixture"),
    ):
        subprocess.run(("git", "-C", str(tmp_path), *args), check=True)
    monkeypatch.setattr(launcher, "ROOT", tmp_path)
    monkeypatch.setattr(launcher, "SOURCE_FILES", copied)
    monkeypatch.setattr(
        launcher,
        "verify_engine_installation",
        lambda: {"backend_version": launcher.BACKEND_VERSION},
    )
    commit, tree, files = launcher.checkout_identity()
    assert len(commit) == len(tree) == 40
    assert set(files) == set(copied)
    (tmp_path / copied[0]).write_text("changed")
    with pytest.raises(ValueError, match="dirty"):
        launcher.checkout_identity()
