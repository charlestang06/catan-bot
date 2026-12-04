from copy import deepcopy
from math import log
from types import SimpleNamespace

import pytest
import torch

from colonist_rl.planner.learned_settlement import SettlementOpeningPlanner
from tools.hexn_openings import _match
from tools.joint_strategy_match import SETUP_PROMPTS, ChanceTape
from tools.seat_graph_opening_rl import Pair, SamplingOpener, update_batch
from tools.seat_graph_study import Decision


class TwoSites(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.scores = torch.nn.Parameter(torch.zeros(2))

    def forward(self, view, memory=None):
        return SimpleNamespace(logits=self.scores, memory=None)


@pytest.mark.parametrize(("sampled", "greedy", "sign"), [(1, 3, 1), (2, 1, -1)])
def test_paired_terminal_credit_and_stale_rollout(sampled, greedy, sign):
    view = SimpleNamespace(legal_actions=[SimpleNamespace(target=i) for i in (8, 13)])
    row = Decision(view, 1, -log(2))
    pair = Pair(3, 1, sampled, greedy, [row, row], [8, 8])
    model = TwoSites()
    reference = deepcopy(model).requires_grad_(False)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.01)
    update = update_batch(model, reference, optimizer, [pair], 1.0)
    assert update["gradient_norm"] > 0 and update["reference_kl"] == pytest.approx(0)
    assert sign * (model.scores[1] - model.scores[0]) > 0
    assert torch.equal(reference.scores, torch.zeros(2))
    with pytest.raises(ValueError, match="changed"):
        update_batch(model, reference, optimizer, [pair], 1.0)


def test_draft_samples_only_the_two_focal_settlements():
    def uniform(view):
        return SimpleNamespace(logits=torch.zeros(len(view.legal_actions)), memory=None)

    driver = _match(81, 2, "v8")
    tape = ChanceTape(404, driver, reuse_observations=True)
    actor = SamplingOpener(uniform, 132)
    greedy = SettlementOpeningPlanner(uniform)
    while (view := driver.view).context.kind in SETUP_PROMPTS:
        if view.player_id == 2:
            action = actor.act(view)
            if view.context.kind == "BUILD_INITIAL_SETTLEMENT":
                assert greedy.act(view) == view.legal_actions[0]
            else:
                assert greedy.act(view) == action
        else:
            action = driver.policies[view.player_id].act(view)
        tape.step(driver, view, action)
    assert len(actor.decisions) == 2
    for row in actor.decisions:
        assert row.view.player_id == 2
        assert row.logp == pytest.approx(-log(len(row.view.legal_actions)))
