"""Real simulator games and audited gameplay regressions."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from colonist_rl.contracts import Action
from colonist_rl.experiment_cli import main
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.turn_win_search import TurnWinPolicy

pytestmark = pytest.mark.gameplay

_SMOKE_BOARD = 880001
_ARMS = {"planner": {"kind": "public_planner"}, "control": {"kind": "heuristic"}}


def _run_panel(tmp_path, capsys, *, max_game_steps):
    manifest = tmp_path / "gameplay.json"
    manifest.write_text(
        json.dumps(
            {
                "format": "colonist-rl.paired-experiment",
                "version": 1,
                "role": "smoke",
                "reference_arm": "control",
                "board_seeds": [_SMOKE_BOARD],
                "arms": _ARMS,
                "opponent_lineup": ["heuristic"] * 3,
                "no_offers": True,
                "max_game_steps": max_game_steps,
                "wall_seconds": 120,
            }
        )
    )
    assert main(["--manifest", str(manifest), "--output-root", str(tmp_path / "runs")]) == 0
    notice = json.loads(capsys.readouterr().out)
    run_dir = Path(notice["run_dir"])
    summary = json.loads((run_dir / "summary.json").read_bytes())
    games = [json.loads(line) for line in (run_dir / "games.jsonl").read_text().splitlines()]
    assert summary["journal_valid"] is True
    assert summary["paired_complete_board_seeds"] == [_SMOKE_BOARD]
    assert summary["paired_summary"]["arms"].keys() == _ARMS.keys()
    assert len(games) == 8
    assert {(row["arm"], row["board_seed"], row["seat"]) for row in games} == {
        (arm, _SMOKE_BOARD, seat) for arm in _ARMS for seat in range(4)
    }
    return summary, games


def test_experiment_cli_plays_complete_games_in_every_seat(tmp_path, capsys):
    summary, games = _run_panel(tmp_path, capsys, max_game_steps=2000)
    assert summary["paired_resolved_board_seeds"] == [_SMOKE_BOARD]
    assert {row["won"] for row in games} == {True, False}

    for row in games:
        assert row["terminated"] and not row["truncated"]
        assert row["winner"] in range(4)
        assert row["won"] is (row["winner"] == row["seat"])
        if row["won"]:
            assert row["victory_points"] >= 10

    for arm, report in summary["paired_summary"]["arms"].items():
        assert report["resolved_games"] == 4
        assert report["wins"] == sum(row["won"] for row in games if row["arm"] == arm)


def test_experiment_cli_does_not_count_truncations_as_losses(tmp_path, capsys):
    summary, games = _run_panel(tmp_path, capsys, max_game_steps=1)
    assert summary["paired_resolved_board_seeds"] == []
    paired = summary["paired_summary"]
    assert paired["contrast_vs_reference"] is None
    for row in games:
        assert row["steps"] == 1
        assert row["truncated"] and not row["terminated"]
        assert row["winner"] is None and row["won"] is None
    for report in paired["arms"].values():
        assert report["truncated_games"] == 4
        assert report["resolved_games"] == 0
        assert report["win_rate"] is None


@pytest.fixture(scope="module")
def audited_endgames():
    path = Path(__file__).with_name("fixtures") / "gameplay-endgames.json"
    return json.loads(path.read_bytes())


def _play_action(game, action):
    view = game.observe()
    assert action in view.legal_actions, (view.context.version, view.player_id, action)
    result = game.step(action)
    game.assert_resource_conservation()
    return result


@pytest.mark.parametrize("name", ["direct_longest_road", "city_trade_longest_road"])
def test_audited_finish_converts_a_recorded_loss_into_a_same_turn_win(audited_endgames, name):
    case = audited_endgames[name]
    game = corrected_game()
    game.reset(seed=case["board_seed"])
    seat = case["focal_seat"]
    checkpoint = case["decision_version"]
    recorded = [Action(**action) for action in case["recorded_actions"]]

    for action in recorded[:checkpoint]:
        _play_action(game, action)
    view = game.observe()
    assert view.context.version == checkpoint
    assert view.context.actor == view.context.turn_owner == seat
    assert view.context.has_rolled
    assert view.own_victory_points == case["known_vp_at_decision"]

    losing_game = deepcopy(game)
    for action in recorded[checkpoint:]:
        loss = _play_action(losing_game, action)
    assert loss.terminated and not loss.truncated
    assert loss.winner == case["winner_on_recorded_path"] != seat

    policy = TurnWinPolicy(PublicTurnPlannerPolicy())
    turn = view.context.turn_number
    for expected in case["winning_route"]:
        view = game.observe()
        assert view.player_id == seat and view.context.turn_number == turn
        action = policy.act(view)
        assert any(action is legal for legal in view.legal_actions)
        assert action == Action(**expected), (name, view.context.version, action)
        win = _play_action(game, action)
    assert win.terminated and not win.truncated
    assert win.winner == seat
    final = game.observe(seat)
    assert final.own_victory_points == final.rules.victory_points
    assert final.players[seat].has_longest_road
