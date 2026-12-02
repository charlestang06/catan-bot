from dataclasses import replace
from types import SimpleNamespace

import pytest
import torch

from colonist_rl.board import BoardSpec, RulesConfig
from colonist_rl.contracts import Action, DecisionContext, Observation, PublicPlayer
from colonist_rl.policy import GraphPolicy
from colonist_rl.race_distill import (
    DistilledRacePolicy,
    fit_matched_students,
    preference_loss,
    rank_episode,
)


def _view(version=1):
    return Observation(
        0,
        BoardSpec.standard(),
        RulesConfig.standard(),
        DecisionContext("PLAY_TURN", 0, 0, version, has_rolled=True),
        (PublicPlayer(0, 6, 0, 0), *(PublicPlayer(i, 3, 0, 0) for i in range(1, 4))),
        (0, 0, 0, 0, 0),
        (0, 0, 0, 0, 0),
        (),
        (),
        0,
        (
            Action("END_TURN"),
            Action("BUILD_CITY", target=1),
            Action("BUILD_SETTLEMENT", target=3),
            Action("BUY_DEVELOPMENT_CARD"),
        ),
    )


class _Teacher:
    def rank(self, view):
        end, city, settlement, _ = view.legal_actions
        return SimpleNamespace(
            raw_action=end,
            action=city,
            roots=(
                SimpleNamespace(action=city, wins=9, points=24),
                SimpleNamespace(action=settlement, wins=9, points=23),
                SimpleNamespace(action=end, wins=7, points=80),
            ),
        )


def test_win_priority_and_close_points_preserve_a_tie_on_the_teacher_slate():
    obs = _view()
    row = rank_episode(((obs, 0),), _Teacher())[0]
    assert row.view is obs
    assert {(p.left, p.right): p.target for p in row.preferences} == {
        (1, 2): 0.5,
        (1, 0): 1.0,
        (2, 0): 1.0,
    }
    logits = torch.zeros(4, requires_grad=True)
    preference_loss(logits, row.preferences).backward()
    assert logits.grad[0] > 0
    assert logits.grad[1] < 0
    assert logits.grad[2] < 0
    assert logits.grad[3] == 0


def test_ranking_rejects_equal_but_noncanonical_menu_actions():
    class BadTeacher(_Teacher):
        def rank(self, view):
            result = super().rank(view)
            result.roots[0].action = replace(result.roots[0].action)
            return result

    with pytest.raises(ValueError, match="original legal action"):
        rank_episode(((_view(), 0),), BadTeacher())


def test_fit_uses_same_schedule_and_initialization_when_ssl_is_identity():
    policy = GraphPolicy(hidden_size=8)
    torch.manual_seed(47)
    original_weights = {key: value.clone() for key, value in policy.state_dict().items()}
    early = replace(_view(0), players=tuple(PublicPlayer(i, 2, 0, 0) for i in range(4)))
    ranked = rank_episode(((early, 0), (_view(1), 0), (_view(2), 0)), _Teacher())
    assert not ranked[0].preferences
    match = fit_matched_students(policy, (ranked,), initialize_ssl=lambda _actor: None, epochs=1)
    assert match.updates == 1
    assert match.labelled_decisions == 2
    assert match.losses["without_ssl"] == match.losses["with_ssl"]
    for key, value in policy.state_dict().items():
        torch.testing.assert_close(original_weights[key], value, rtol=0, atol=0)
        torch.testing.assert_close(
            match.without_ssl.state_dict()[key], match.with_ssl.state_dict()[key], rtol=0, atol=0
        )
    assert not torch.equal(match.with_ssl.gru.weight_ih, original_weights["gru.weight_ih"])


def test_distilled_policy_obeys_singleton_guard_and_scores_only_proposed_actions():
    class Proposer:
        def candidates(self, obs):
            if obs.context.version == 1:
                return (obs.legal_actions[0],)
            return (obs.legal_actions[0], obs.legal_actions[2])

    graph = GraphPolicy(hidden_size=8)
    with torch.no_grad():
        for param in graph.parameters():
            param.zero_()
    actor = DistilledRacePolicy(graph, Proposer())
    before, after = _view(), _view(2)
    action, memory = actor.act(before, deterministic=True)
    assert action is before.legal_actions[0]
    torch.testing.assert_close(memory, graph.recurrent_step(before))
    next_action, next_memory = actor.act(after, memory, deterministic=True)
    assert next_action is after.legal_actions[0]
    torch.testing.assert_close(next_memory, graph.recurrent_step(after, memory))


def test_confirmation_admission_requires_frozen_source_and_positive_game_result():
    from tools.race_distill_study import require_confirmation

    source = {"commit": "frozen"}
    boards = list(range(64))
    result = {
        "schema": "colonist-rl.race-teacher-study/1",
        "role": "confirmation",
        "advanced": True,
        "games": 768,
        "boards": boards,
        "wins": {"teacher": 100, "raw": 72, "heuristic": 64},
        "contrasts": {
            "raw": {"rate_difference": 28 / 256, "board_interval": [0.01, 0.2]},
            "heuristic": {"rate_difference": 36 / 256, "board_interval": [0.02, 0.3]},
        },
        "source": source,
    }
    require_confirmation(result, source=source, board_seeds=tuple(boards))
    for changed in ({"advanced": False}, {"role": "pilot"}, {"games": 767}, {"source": {}}):
        with pytest.raises(ValueError, match="qualified teacher"):
            require_confirmation({**result, **changed}, source=source, board_seeds=tuple(boards))
