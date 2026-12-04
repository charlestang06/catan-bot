"""Run directed V9 variants through the public game commands."""

import json

import pytest

from colonist_rl.cli import main
from colonist_rl.planner.v9_neural_value import NeuralValuePolicy
from colonist_rl.simulator import FourPlayerGame
from colonist_rl.training import evaluate


@pytest.mark.parametrize(
    ("command", "candidate", "identity"),
    [
        ("evaluate", "v9-directed", "public-planner-v9"),
        ("simulate", "v9-robber", "public-planner-v9+robber-forecast"),
        ("simulate", "v9-neural-value", "v9-neural-economic-value"),
        ("evaluate", "v9-robber-neural-value", "v9-neural-economic-value+robber-forecast"),
    ],
)
def test_directed_v9_presets_use_the_selected_policy_at_each_seat(
    command, candidate, identity, capsys
):
    assert (
        main(
            [
                command,
                "--candidate",
                candidate,
                "--baseline",
                candidate,
                "--games",
                "1",
                "--max-game-steps",
                "18",
            ]
        )
        == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["candidate"] == report["baseline"] == candidate
    assert (
        report["candidate_identity"]
        == report["baseline_identity"]
        == identity + "+v9-one-roll-race-market"
    )
    assert report["outcomes"][0]["action_kind_counts"]["BUILD_SETTLEMENT"] == 2
    assert "focal_offers" in report
    assert "focal_multi_recipient_offers" not in report


@pytest.mark.gameplay
@pytest.mark.parametrize(
    "lineup",
    [
        ("v9", "heuristic", "v9"),
        ("v9-directed", "heuristic", "v9-robber"),
    ],
)
def test_each_directed_offer_updates_its_own_partner_once_at_mixed_tables(monkeypatch, lineup):
    replies = {}
    observe = NeuralValuePolicy.observe_trade_reply

    def record(self, version, turn, partner, *, accepted):
        assert observe(self, version, turn, partner, accepted=accepted)
        key = (version, turn, partner)
        assert key not in replies
        replies[key] = accepted
        return True

    monkeypatch.setattr(NeuralValuePolicy, "observe_trade_reply", record)
    report = evaluate(games=1, seed=100000, candidate="v9-neural-value", opponent_lineup=lineup)
    assert report["resolved_games"] == 1
    assert len(replies) == report["focal_offers"]
    assert 0 < report["focal_offers_accepted"] == sum(replies.values()) < len(replies)
    assert report["opponent_lineup"] == list(lineup)
    assert report["opponent_lineup_identities"][1] is None


def test_dynamic_and_directed_v9_tables_share_deck_and_turn_indexed_rolls(monkeypatch):
    step = FourPlayerGame.step
    decks, rolls = [], []

    def record(game, action):
        if game.version == 0:
            decks.append(tuple(game.game.state.development_listdeck))
            rolls.append({})
        turn = game.observe().context.turn_number
        result = step(game, action)
        if action.kind == "ROLL":
            event = next(e for e in reversed(result.observation.events) if e.kind == "DICE_ROLL")
            rolls[-1][turn] = event.count
        return result

    monkeypatch.setattr(FourPlayerGame, "step", record)
    for candidate, baseline in [
        ("v9", "heuristic"),
        ("v9-directed", "heuristic"),
        ("heuristic", "v9-robber"),
    ]:
        evaluate(games=1, seed=36, max_game_steps=42, candidate=candidate, baseline=baseline)
    assert len(decks) == 3 and len(set(decks)) == 1
    shared_turns = set.intersection(*(set(game) for game in rolls))
    assert len(shared_turns) >= 3
    assert all(len({game[turn] for game in rolls}) == 1 for turn in shared_turns)
