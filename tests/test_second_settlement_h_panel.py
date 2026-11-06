"""Frozen full-game H panel mechanics on excluded public fixtures."""


def test_learned_full_game_uses_original_public_action_and_records_root(monkeypatch):
    from types import SimpleNamespace

    from colonist_rl.second_settlement_outcome import FEATURE_COLUMNS, FrozenSecondSettlementValue
    from tools import second_settlement_h_panel as panel
    from tools.second_settlement_counterfactual import capture_second_root

    root = capture_second_root(7, 3)
    view = root.view
    selected = []

    class FakeGame:
        def __init__(self, *, max_steps):
            assert max_steps == 20_000
            self._view = view

        def reset(self, seed):
            assert seed == 7
            return self._view

        def observe(self):
            return self._view

        def step(self, action):
            assert any(action is legal for legal in self._view.legal_actions)
            selected.append(action)
            return SimpleNamespace(terminated=True, truncated=False, winner=3)

        def _actual_vp(self):
            return (8, 8, 8, 10)

    monkeypatch.setattr(panel, "FourPlayerGame", FakeGame)
    n = len(FEATURE_COLUMNS)
    model = FrozenSecondSettlementValue((0.0,) * n, (1.0,) * n, (0.0,) * n, (0.0,) * n)
    public_roots = []
    outcome = panel.run_h_game(
        7,
        3,
        "learned",
        model=model,
        deadline=None,
        on_public_root=lambda packet: public_roots.append(packet) or "a" * 64,
    )
    assert selected == [root.raw_action]
    assert outcome.won and outcome.winner == 3
    assert outcome.focal_final_vp == 10
    assert outcome.root_sha256 == "a" * 64
    assert len(public_roots) == 1
    packet = public_roots[0]
    assert packet["raw_index"] == packet["selected_index"] == root.raw_index
    assert packet["candidate_indices"] == list(root.candidate_indices)
    assert packet["public_observation_sha256"]
    assert "development_listdeck" not in str(packet)


def test_fresh_h_panel_schedules_and_gates_are_exact():
    from tools.second_settlement_h_panel import panel_schedule

    assert panel_schedule("H_PILOT") == tuple(
        (board, seat, arm)
        for board in range(157650064, 157650080)
        for seat in range(4)
        for arm in ("raw", "learned", "H")
    )
    assert len(panel_schedule("H_PILOT")) == 192
    assert len(panel_schedule("H_CONFIRMATION")) == 1152


def test_h_panel_journals_public_roots_and_completed_games_exclusively(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import second_settlement_h_panel as panel

    schedule = tuple((7, 3, arm) for arm in panel.ARMS)

    def fake_game(board, seat, arm, *, model, deadline, on_public_root):
        assert deadline > 0
        public_sha = "a" * 64 if arm != "H" else "b" * 64
        selected = 2 if arm == "learned" else 1
        root_sha = on_public_root(
            {
                "format": "second-settlement-h-public-root/1",
                "board_seed": board,
                "focal_seat": seat,
                "arm": arm,
                "public_observation_sha256": public_sha,
                "raw_index": 1,
                "selected_index": selected,
            }
        )
        return panel.HGameOutcome(
            board,
            seat,
            arm,
            3,
            True,
            10,
            8,
            123,
            root_sha,
            public_sha,
            1,
            selected,
            arm == "learned",
            0.001,
            True,
        )

    monkeypatch.setattr(panel, "run_h_game", fake_game)
    output = tmp_path / "run"
    result = panel.run_panel_journals(
        output,
        role="H_PILOT",
        schedule=schedule,
        model=None,
        manifest_sha256="c" * 64,
        deadline_seconds=3600,
    )
    assert result["completed_games"] == 3
    assert len(list((output / "games").glob("*.json"))) == 3
    assert len(list((output / "public-roots").glob("*.json"))) == 3
    assert json.loads((output / "RESULT.json").read_text())["completed_games"] == 3
    with pytest.raises(FileExistsError):
        panel.run_panel_journals(
            output,
            role="H_PILOT",
            schedule=schedule,
            model=None,
            manifest_sha256="c" * 64,
            deadline_seconds=3600,
        )


def test_h_panel_failure_keeps_prior_game_and_public_root(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import second_settlement_h_panel as panel

    schedule = tuple((7, 3, arm) for arm in panel.ARMS)
    calls = 0

    def fake_game(board, seat, arm, *, model, deadline, on_public_root):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise TimeoutError("synthetic H deadline")
        public_sha = "a" * 64
        root_sha = on_public_root(
            {
                "format": "second-settlement-h-public-root/1",
                "board_seed": board,
                "focal_seat": seat,
                "arm": arm,
                "public_observation_sha256": public_sha,
                "raw_index": 1,
                "selected_index": 1,
            }
        )
        return panel.HGameOutcome(
            board,
            seat,
            arm,
            3,
            True,
            10,
            8,
            123,
            root_sha,
            public_sha,
            1,
            1,
            False,
            0.001,
            True,
        )

    monkeypatch.setattr(panel, "run_h_game", fake_game)
    output = tmp_path / "run"
    with pytest.raises(TimeoutError, match="synthetic H deadline"):
        panel.run_panel_journals(
            output,
            role="H_PILOT",
            schedule=schedule,
            model=None,
            manifest_sha256="c" * 64,
            deadline_seconds=3600,
        )
    assert len(list((output / "games").glob("*.json"))) == 1
    assert len(list((output / "public-roots").glob("*.json"))) == 1
    assert json.loads((output / "FAILED.json").read_text())["completed_games"] == 1


def test_h_panel_launcher_requires_exact_positive_prior_gate(tmp_path):
    import json

    import pytest

    from tools.run_second_settlement_h_panel import check_prior_gate
    from tools.second_settlement_counterfactual import write_exclusive_json

    model_sha = "a" * 64
    fit_sha = "c" * 64
    report = {
        "format": "second-settlement-label-validation/1",
        "gate": "OPEN_H_PILOT",
        "model_sha256": model_sha,
        "fit_readout_sha256": fit_sha,
        "board_count": 16,
        "case_count": 64,
        "matched_games": 2560,
        "changed_roots": 8,
        "changed_boards": 4,
        "learned_minus_raw_net_wins": 8,
    }
    path = tmp_path / "LABEL-VALIDATION-READOUT.json"
    sha = write_exclusive_json(path, report)
    check_prior_gate(
        "H_PILOT",
        path,
        expected_sha256=sha,
        model_sha256=model_sha,
        fit_sha256=fit_sha,
    )
    with pytest.raises(ValueError, match="prior|gate|model"):
        check_prior_gate(
            "H_PILOT",
            path,
            expected_sha256=sha,
            model_sha256="b" * 64,
            fit_sha256=fit_sha,
        )
    with pytest.raises(ValueError, match="prior|gate|model|fit"):
        check_prior_gate(
            "H_PILOT",
            path,
            expected_sha256=sha,
            model_sha256=model_sha,
            fit_sha256="d" * 64,
        )
    path.write_text(json.dumps(dict(report, gate="STOP_LABEL_VALIDATION")))
    with pytest.raises(ValueError, match="SHA-256"):
        check_prior_gate(
            "H_PILOT",
            path,
            expected_sha256=sha,
            model_sha256=model_sha,
            fit_sha256=fit_sha,
        )


def test_h_confirmation_requires_same_fit_and_label_receipt_as_pilot(tmp_path):
    import pytest

    from tools.run_second_settlement_h_panel import check_prior_gate
    from tools.second_settlement_counterfactual import write_exclusive_json

    model_sha, fit_sha, label_sha = "a" * 64, "b" * 64, "c" * 64
    report = {
        "format": "second-settlement-h-pilot/1",
        "gate": "OPEN_H_CONFIRMATION",
        "model_sha256": model_sha,
        "fit_readout_sha256": fit_sha,
        "prior_gate_sha256": label_sha,
        "planned_games": 192,
        "completed_games": 192,
        "blind_audit_passed": True,
    }
    path = tmp_path / "H-PILOT-READOUT.json"
    sha = write_exclusive_json(path, report)
    check_prior_gate(
        "H_CONFIRMATION",
        path,
        expected_sha256=sha,
        model_sha256=model_sha,
        fit_sha256=fit_sha,
        label_sha256=label_sha,
    )
    with pytest.raises(ValueError, match="prior|gate|label"):
        check_prior_gate(
            "H_CONFIRMATION",
            path,
            expected_sha256=sha,
            model_sha256=model_sha,
            fit_sha256=fit_sha,
            label_sha256="d" * 64,
        )
    with pytest.raises(ValueError, match="prior|gate|fit"):
        check_prior_gate(
            "H_CONFIRMATION",
            path,
            expected_sha256=sha,
            model_sha256=model_sha,
            fit_sha256="e" * 64,
            label_sha256=label_sha,
        )


def test_h_confirmation_freeze_binds_explicit_positive_label_receipt(tmp_path, monkeypatch):
    import json

    import pytest

    from tools import run_second_settlement_h_panel as launcher
    from tools.second_settlement_counterfactual import write_exclusive_json

    model_sha, fit_sha = "a" * 64, "b" * 64
    label = tmp_path / "LABEL-VALIDATION-READOUT.json"
    label_sha = write_exclusive_json(
        label,
        {
            "format": "second-settlement-label-validation/1",
            "gate": "OPEN_H_PILOT",
            "model_sha256": model_sha,
            "fit_readout_sha256": fit_sha,
            "board_count": 16,
            "case_count": 64,
            "matched_games": 2560,
            "changed_roots": 8,
            "changed_boards": 4,
            "learned_minus_raw_net_wins": 8,
        },
    )
    pilot = tmp_path / "H-PILOT-READOUT.json"
    pilot_sha = write_exclusive_json(
        pilot,
        {
            "format": "second-settlement-h-pilot/1",
            "gate": "OPEN_H_CONFIRMATION",
            "model_sha256": model_sha,
            "fit_readout_sha256": fit_sha,
            "prior_gate_sha256": label_sha,
            "planned_games": 192,
            "completed_games": 192,
            "blind_audit_passed": True,
        },
    )
    monkeypatch.setattr(launcher, "_ignored_output", lambda path: path)
    monkeypatch.setattr(launcher, "_check_clearance", lambda path: None)
    monkeypatch.setattr(launcher, "_model_and_fit", lambda *args: object())
    monkeypatch.setattr(launcher, "checkout_identity", lambda: ("c" * 40, "d" * 40, {}))
    output = tmp_path / "confirmation"
    args = [
        "freeze",
        "--role",
        "H_CONFIRMATION",
        "--output",
        str(output),
        "--clearance-dir",
        str(tmp_path),
        "--model",
        str(tmp_path / "model.json"),
        "--model-sha256",
        model_sha,
        "--fit-readout",
        str(tmp_path / "FIT-READOUT.json"),
        "--fit-readout-sha256",
        fit_sha,
        "--prior-readout",
        str(pilot),
        "--prior-sha256",
        pilot_sha,
        "--label-readout",
        str(label),
        "--label-sha256",
        label_sha,
    ]
    assert launcher.main(args) == 0
    manifest = json.loads((output / "MANIFEST.json").read_text())
    assert manifest["label_validation_readout_sha256"] == label_sha
    with pytest.raises((SystemExit, ValueError)):
        launcher.main([arg for arg in args if arg not in ("--label-sha256", label_sha)])


def test_raw_second_settlement_latency_includes_raw_planning(monkeypatch):
    from types import SimpleNamespace

    from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy as RealPlanner
    from tools import second_settlement_h_panel as panel
    from tools.second_settlement_counterfactual import capture_second_root

    view = capture_second_root(7, 3).view
    clock = SimpleNamespace(value=0.0)
    monkeypatch.setattr(
        panel.time,
        "perf_counter",
        lambda: clock.value,
    )

    class DelayedPlanner(RealPlanner):
        def plan(self, observation):
            result = super().plan(observation)
            clock.value += 0.25
            return result

    class OneStepGame:
        def __init__(self, *, max_steps):
            assert max_steps == 20_000

        def reset(self, seed):
            assert seed == 7
            return view

        def observe(self):
            return view

        def step(self, action):
            assert any(action is legal for legal in view.legal_actions)
            return SimpleNamespace(terminated=True, truncated=False, winner=3)

        def _actual_vp(self):
            return (8, 8, 8, 10)

    monkeypatch.setattr(panel, "PublicTurnPlannerPolicy", DelayedPlanner)
    monkeypatch.setattr(panel, "FourPlayerGame", OneStepGame)
    outcome = panel.run_h_game(
        7,
        3,
        "raw",
        model=None,
        deadline=None,
        on_public_root=lambda packet: "a" * 64,
    )
    assert outcome.selection_seconds == 0.25


def test_h_game_uses_step_result_public_observation_for_next_player(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    from tools import second_settlement_h_panel as panel
    from tools.second_settlement_counterfactual import capture_second_root

    first = capture_second_root(7, 3).view
    second = replace(first, player_id=0)

    class TwoStepGame:
        def __init__(self, *, max_steps):
            assert max_steps == 20_000
            self.steps = 0
            self.observe_calls = 0

        def reset(self, seed):
            assert seed == 7
            return first

        def observe(self):
            self.observe_calls += 1
            if self.observe_calls > 1:
                raise AssertionError("the step result already carried the next public view")
            return first

        def step(self, action):
            current = first if self.steps == 0 else second
            assert any(action is legal for legal in current.legal_actions)
            self.steps += 1
            return SimpleNamespace(
                observation=second,
                terminated=self.steps == 2,
                truncated=False,
                winner=3 if self.steps == 2 else None,
            )

        def _actual_vp(self):
            return (8, 8, 8, 10)

    monkeypatch.setattr(panel, "FourPlayerGame", TwoStepGame)
    outcome = panel.run_h_game(
        7,
        3,
        "raw",
        model=None,
        deadline=None,
        on_public_root=lambda packet: "a" * 64,
    )
    assert outcome.steps == 2 and outcome.resolved


def test_simulator_step_result_matches_immediate_current_public_observation():
    from tools.second_settlement_counterfactual import capture_second_root

    root = capture_second_root(7, 3)
    result = root.game.step(root.raw_action)
    assert result.observation == root.game.observe()
