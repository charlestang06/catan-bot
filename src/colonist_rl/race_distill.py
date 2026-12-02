"""Matched student fitting from a qualified race planner's public preferences."""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from typing import Protocol

import torch
from torch import nn
from torch.nn.functional import binary_cross_entropy_with_logits

from .contracts import Action, Observation
from .policy import GraphPolicy

# The teacher scores 48 trajectories. Small point differences at equal win count
# are weak evidence: one aggregate point is 1/48 of a point per trajectory.
POINT_TIE_MARGIN = 6


class _RootScore(Protocol):
    action: Action
    wins: int
    points: int


class _Ranking(Protocol):
    action: Action
    raw_action: Action
    roots: tuple[_RootScore, ...]


class _Teacher(Protocol):
    def rank(self, view: Observation) -> _Ranking: ...


class _Proposer(Protocol):
    def candidates(self, view: Observation) -> tuple[Action, ...]: ...


@dataclass(frozen=True)
class Preference:
    """Teacher comparison of two indices in the original legal action menu."""

    left: int
    right: int
    target: float


@dataclass(frozen=True)
class RankedRow:
    view: Observation
    preferences: tuple[Preference, ...] = ()


RankedEpisode = tuple[RankedRow, ...]


def _menu_indices(view: Observation, actions: tuple[Action, ...]) -> tuple[int, ...]:
    positions = {id(action): index for index, action in enumerate(view.legal_actions)}
    if len(positions) != len(view.legal_actions) or any(id(a) not in positions for a in actions):
        raise ValueError("teacher must return each original legal action from the current menu")
    indices = tuple(positions[id(a)] for a in actions)
    if len(set(indices)) != len(indices):
        raise ValueError("teacher returned a duplicate legal candidate index")
    return indices


def _eligible(view: Observation) -> bool:
    return (
        view.context.kind in ("PLAY_TURN", "TURN")
        and view.context.actor == view.context.turn_owner == view.player_id
        and view.context.has_rolled
        and not view.context.free_roads
        and view.own_victory_points >= 6
        and len(view.legal_actions) > 1
    )


def _pair_target(left: _RootScore, right: _RootScore) -> float:
    wins = left.wins - right.wins
    points = left.points - right.points
    if wins:
        return float(wins > 0)
    if abs(points) <= POINT_TIE_MARGIN:
        return 0.5
    return float(points > 0)


def _validate_capture(history: tuple[tuple[Observation, int], ...]) -> None:
    if not history:
        raise ValueError("episode requires at least one captured own decision")
    first = history[0][0]
    previous = -1
    for view, action_index in history:
        if (
            view.player_id != first.player_id
            or view.context.actor != view.player_id
            or view.context.version <= previous
            or view.board != first.board
            or view.rules != first.rules
            or type(action_index) is not int
            or not 0 <= action_index < len(view.legal_actions)
        ):
            raise ValueError("episode must contain ordered, exact decisions from one focal seat")
        previous = view.context.version


def rank_episode(
    history: tuple[tuple[Observation, int], ...],
    teacher: _Teacher,
    *,
    max_teacher_calls: int = 8,
) -> RankedEpisode:
    """Label up to eight evenly spaced eligible rows and keep the full own prefix.

    The target is informative when the teacher changes the incumbent action or
    when the recorded source policy chose a different action. The action taken
    helps select useful disagreements and never serves as a ranking target.
    """
    if type(max_teacher_calls) is not int or max_teacher_calls < 1:
        raise ValueError("max_teacher_calls must be a positive integer")
    _validate_capture(history)
    eligible = [index for index, (view, _) in enumerate(history) if _eligible(view)]
    count = min(len(eligible), max_teacher_calls)
    picked = {eligible[(2 * i + 1) * len(eligible) // (2 * count)] for i in range(count)}
    rows = []
    for index, (view, executed_index) in enumerate(history):
        preferences = ()
        if index in picked:
            decision = teacher.rank(view)
            chosen, raw = _menu_indices(view, (decision.action,)) + _menu_indices(
                view, (decision.raw_action,)
            )
            roots = decision.roots
            root_indices = _menu_indices(view, tuple(root.action for root in roots))
            if len(roots) > 1:
                if chosen not in root_indices or raw not in root_indices:
                    raise ValueError("ranked slate must include the selected and incumbent actions")
                if len(roots) > 6 or any(
                    type(root.wins) is not int
                    or not 0 <= root.wins <= 48
                    or type(root.points) is not int
                    for root in roots
                ):
                    raise ValueError("invalid race teacher slate or score")
                if chosen != raw or chosen != executed_index:
                    preferences = tuple(
                        Preference(left, right, _pair_target(a, b))
                        for (left, a), (right, b) in itertools.combinations(
                            zip(root_indices, roots, strict=True), 2
                        )
                    )
        rows.append(RankedRow(view, preferences))
    return tuple(rows)


def preference_loss(logits: torch.Tensor, preferences: tuple[Preference, ...]) -> torch.Tensor:
    """Pairwise cross-entropy on teacher roots, with equal-logit targets for ties."""
    if (
        logits.ndim != 1
        or not preferences
        or any(
            type(p.left) is not int
            or type(p.right) is not int
            or p.left == p.right
            or not 0 <= p.left < len(logits)
            or not 0 <= p.right < len(logits)
            or p.target not in (0.0, 0.5, 1.0)
            for p in preferences
        )
    ):
        raise ValueError("preferences must compare distinct current legal action indices")
    left, right, targets = zip(*((p.left, p.right, p.target) for p in preferences), strict=True)
    return binary_cross_entropy_with_logits(
        logits[list(left)] - logits[list(right)], logits.new_tensor(targets)
    )


@dataclass(frozen=True)
class MatchedStudents:
    without_ssl: GraphPolicy
    with_ssl: GraphPolicy
    losses: dict[str, tuple[float, ...]]
    updates: int
    labelled_decisions: int


def _training_batches(episodes, *, epochs, batch_size, seed):
    generator = random.Random(seed)
    for _epoch in range(epochs):
        order = list(range(len(episodes)))
        generator.shuffle(order)
        for start in range(0, len(order), batch_size):
            yield tuple(episodes[i] for i in order[start : start + batch_size])


def _update(policy, optimizer, batch, chunk_size):
    """Replay each episode through its last labelled row under one set of weights."""
    label_count = sum(bool(row.preferences) for episode in batch for row in episode)
    memories = [None] * len(batch)
    optimizer.zero_grad(set_to_none=True)
    total = 0.0
    last = max(map(len, batch))
    for start in range(0, last, chunk_size):
        losses = []
        for step in range(start, min(start + chunk_size, last)):
            active = [i for i, episode in enumerate(batch) if step < len(episode)]
            labelled = [i for i in active if batch[i][step].preferences]
            prefix = [i for i in active if not batch[i][step].preferences]
            if labelled:
                outputs = policy.forward_many(
                    tuple(batch[i][step].view for i in labelled),
                    tuple(memories[i] for i in labelled),
                )
                for i, output in zip(labelled, outputs, strict=True):
                    memories[i] = output.memory
                    losses.append(preference_loss(output.logits, batch[i][step].preferences))
            if prefix:
                recurrent = policy.recurrent_many(
                    tuple(batch[i][step].view for i in prefix),
                    tuple(memories[i] for i in prefix),
                )
                for i, memory in zip(prefix, recurrent, strict=True):
                    memories[i] = memory
        if losses:
            contribution = torch.stack(losses).sum() / label_count
            if not torch.isfinite(contribution):
                raise ValueError("nonfinite teacher preference loss")
            contribution.backward()
            total += float(contribution.detach())
        memories = [memory.detach() if memory is not None else None for memory in memories]
    torch.nn.utils.clip_grad_norm_(policy.parameters(), 1.0, error_if_nonfinite=True)
    optimizer.step()
    return total


def fit_matched_students(
    parent: GraphPolicy,
    ranked_episodes: tuple[RankedEpisode, ...],
    *,
    initialize_ssl: Callable[[GraphPolicy], None],
    epochs: int = 4,
    batch_size: int = 4,
    chunk_size: int = 16,
    learning_rate: float = 0.0003,
    seed: int = 20261202,
) -> MatchedStudents:
    """Fit two fresh copies with the same episode order and optimizer updates.

    The caller supplies TRAIN episodes and a backbone initializer. Recurrent
    prefixes are replayed under current weights for each update; gradients span
    up to ``chunk_size`` own decisions at a time.
    """
    if any(type(n) is not int or n < 1 for n in (epochs, batch_size, chunk_size)):
        raise ValueError("epochs, batch_size and chunk_size must be positive integers")
    if not math.isfinite(learning_rate) or learning_rate <= 0:
        raise ValueError("learning_rate must be finite and positive")
    episodes = []
    for episode in ranked_episodes:
        last = max((i for i, row in enumerate(episode) if row.preferences), default=-1)
        if last >= 0:
            _validate_capture(tuple((row.view, 0) for row in episode[: last + 1]))
            episodes.append(episode[: last + 1])
    if not episodes:
        raise ValueError("distillation requires informative teacher preferences")
    without_ssl = deepcopy(parent).requires_grad_(True).train()
    with_ssl = deepcopy(parent).requires_grad_(True).train()
    initialize_ssl(with_ssl)
    before = without_ssl.state_dict()
    after = with_ssl.state_dict()
    backbone = {"node_in", "self_layers", "neighbor_layers", "state_in", "gru"}
    if any(
        not torch.equal(before[key], after[key])
        for key in before
        if key.split(".")[0] not in backbone
    ):
        raise ValueError("SSL initializer changed a non-backbone tensor")
    actors = {"without_ssl": without_ssl, "with_ssl": with_ssl}
    optimizers = {
        name: torch.optim.Adam(actor.parameters(), lr=learning_rate)
        for name, actor in actors.items()
    }
    losses = {name: [] for name in actors}
    for batch in _training_batches(episodes, epochs=epochs, batch_size=batch_size, seed=seed):
        for name, actor in actors.items():
            losses[name].append(_update(actor, optimizers[name], batch, chunk_size))
    return MatchedStudents(
        without_ssl.eval(),
        with_ssl.eval(),
        {name: tuple(values) for name, values in losses.items()},
        len(losses["with_ssl"]),
        sum(bool(row.preferences) for episode in episodes for row in episode),
    )


class DistilledRacePolicy(nn.Module):
    """Use the teacher's bounded proposal slate and the student's learned scores."""

    def __init__(
        self,
        policy: GraphPolicy,
        proposer: _Proposer,
        *,
        project_view: Callable[[Observation], Observation] | None = None,
    ):
        super().__init__()
        self.policy = policy
        self.proposer = proposer
        self.project_view = project_view

    @torch.no_grad()
    def act(self, view: Observation, memory=None, *, deterministic=True):
        projected = self.project_view(view) if self.project_view is not None else view
        candidates = self.proposer.candidates(projected)
        indices = _menu_indices(view, candidates)
        if not candidates:
            raise ValueError("proposer returned an empty legal slate")
        if len(candidates) == 1:
            return candidates[0], self.policy.recurrent_step(projected, memory).detach()
        output = self.policy(projected, memory)
        scores = output.logits[list(indices)]
        if not torch.isfinite(scores).all():
            raise ValueError("student produced a nonfinite candidate logit")
        index = (
            scores.argmax()
            if deterministic
            else torch.distributions.Categorical(logits=scores).sample()
        )
        return candidates[index.item()], output.memory.detach()
