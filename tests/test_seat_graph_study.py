from math import log
from types import SimpleNamespace

import pytest
import torch

from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_ssl import post_roll_decision
from tools.joint_strategy_match import ChanceTape, new_match
from tools.seat_graph_study import (
    Decision,
    Episode,
    board_splits,
    forecast_baselines,
    observe_consequences,
    outputs,
    reinforce_loss,
    shared_rolls,
)


class TinyPolicy(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.actor_logits = torch.nn.Parameter(torch.zeros(2))
        self.winner_logits = torch.nn.Parameter(torch.zeros(4))

    def forward(self, view, memory):
        return SimpleNamespace(
            logits=self.actor_logits,
            win_logits=self.winner_logits,
            action_win_logits=self.winner_logits.expand(2, 4),
            memory=None,
        )


def test_terminal_gradient_increases_selected_winner_move():
    model = TinyPolicy()
    row = Decision(SimpleNamespace(player_id=2), 1, -log(2))
    episode = Episode(1, 0, 2, [row], ())
    loss, metrics = reinforce_loss(model, [episode])
    loss.backward()
    assert metrics["seat_win_rewards"] == 1
    assert model.actor_logits.grad[1] < 0 < model.actor_logits.grad[0]
    episode.winner = 0
    assert int(next(outputs(model, episode))[2]) == 2
    model.zero_grad()
    reinforce_loss(model, [episode])[0].backward()
    assert model.actor_logits.grad[0] < 0 < model.actor_logits.grad[1]


def test_off_policy_samples_are_rejected():
    episode = Episode(1, 0, 0, [Decision(SimpleNamespace(player_id=0), 0, 0.0)], ())
    with pytest.raises(ValueError, match="current policy"):
        reinforce_loss(TinyPolicy(), [episode])
    episode.decisions[0].logp = None
    with pytest.raises(ValueError, match="sampled"):
        reinforce_loss(TinyPolicy(), [episode])


def test_disjoint_boards_and_shared_roll_checks():
    splits = board_splits(60, 2, 3, 2)
    assert [n for split in splits.values() for n in split] == list(range(60, 67))
    with pytest.raises(ValueError):
        board_splits(60, 1, 0, 1)
    shared_rolls(((1, 7),), ((1, 7), (2, 8)))
    with pytest.raises(RuntimeError, match="different dice"):
        shared_rolls(((1, 7),), ((1, 6),))


def test_frequency_baseline_only_sees_training_labels():
    view = SimpleNamespace(hand=(1, 0, 0, 0, 0))
    train = [Decision(view, 0, None, {0: (1, 0, 0, 0, 0), 1: (0, 0, 0, 0, 0)})]
    heldout = [Decision(view, 0, None, {0: (0, 1, 0, 0, 0), 1: (0, 1, 0, 0, 0)})]
    result = forecast_baselines(train, heldout)
    assert result["train_branch_resource_frequencies"] == [0.5, 0, 0, 0, 0]
    assert result["resource_brier_train_frequency"] == 0.25
    assert result["resource_brier_current_hand_persistence"] == 0.4


@pytest.mark.gameplay
def test_factual_branch_matches_observed_hand_and_leaves_original_root_intact():
    driver = new_match(426131990, 0, "heuristics")
    stocks = [PlannerPolicy() for _ in range(4)]
    tape = ChanceTape(728, driver, reuse_observations=True)
    view = driver.view
    seat = view.player_id
    first = stocks[seat].act(view)
    target, rolls = observe_consequences(driver, stocks, tape, view, first)
    assert driver.view == view and tape.rolls == []
    tape.step(driver, view, first)
    for _ in range(100):
        view = driver.view
        if view.player_id == seat and post_roll_decision(view):
            assert target == tuple(int(count > 0) for count in view.hand)
            assert rolls == tuple(tape.rolls)
            return
        tape.step(driver, view, stocks[view.player_id].act(view))
    pytest.fail("The game never reached the acting player's first post-roll decision")
