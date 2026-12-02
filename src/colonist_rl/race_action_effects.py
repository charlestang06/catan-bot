"""Paired short-horizon interventions from corrected Catan sessions."""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass
from itertools import combinations

import numpy as np

from .adapters.observation_io import observation_to_dict
from .contracts import DEVELOPMENT_CARDS, Action, Observation
from .opponents import HeuristicPolicy
from .public_turn_planner import PublicTurnPlannerPolicy
from .race_ssl import (
    NONE,
    _exchange,
    _geometry_recipes,
    _per_roll,
    _project_root,
    point_opportunity,
    post_roll_decision,
    public_forecast_view,
)
from .simulator import FourPlayerGame, corrected_game, require_corrected_game

TRAIN_BOARDS = tuple(range(169030000, 169030012))
HOLDOUT_BOARDS = tuple(range(169030100, 169030108))
END, TRADE, BUY = "END_TURN", "MARITIME_TRADE", "BUY_DEVELOPMENT_CARD"
CASES_PER_KIND = 3
REPLICATES = 4
_PLAY = {
    "KNIGHT": "PLAY_KNIGHT_CARD",
    "YEAR_OF_PLENTY": "PLAY_YEAR_OF_PLENTY",
    "MONOPOLY": "PLAY_MONOPOLY",
    "ROAD_BUILDING": "PLAY_ROAD_BUILDING",
}
_TARGETS = ("own_feasible", "own_point", "rival_point", "rival_win")


def board_jobs() -> tuple[tuple[str, int, int], ...]:
    return tuple(
        (role, board, board % 4)
        for role, boards in (("train", TRAIN_BOARDS), ("holdout", HOLDOUT_BOARDS))
        for board in boards
    )


def _deficits(hand, recipes) -> tuple[int, ...]:
    return tuple(sum(max(0, c - h) for c, h in zip(cost, hand, strict=True)) for cost in recipes)


def candidate_indices(view: Observation) -> tuple[int, ...] | None:
    """Nominate END, the strongest point-deficit-improving trade, and legal BUY."""
    if not post_roll_decision(view):
        return None
    recipes = _geometry_recipes(view, view.player_id)
    before = _deficits(view.hand, recipes)
    trades = []
    choices = {
        action.kind: i for i, action in enumerate(view.legal_actions) if action.kind != TRADE
    }
    for i, action in enumerate(view.legal_actions):
        if action.kind != TRADE or not before:
            continue
        after = _deficits(_exchange(view.hand, action), recipes)
        if min(after) < min(before):
            trades.append((min(after), sum(after), sum(action.give), i))
    indices = (choices[END],)
    if trades:
        indices += (min(trades)[-1],)
    if BUY in choices:
        indices += (choices[BUY],)
    return indices if len(indices) > 1 else None


def _key(seed: int, *coordinates: int) -> int:
    data = ":".join(map(str, (seed, *coordinates))).encode()
    return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest())


@dataclass(frozen=True)
class BranchOutcome:
    own_feasible: bool
    own_point: bool
    rival_point: bool
    rival_win: bool
    own_win: bool
    next_turn_reached: bool
    completed_next_turn: bool
    draw: str | None
    matching_play: bool
    dice: tuple[tuple[int, int], ...]
    steps: int


def _branch(before: FourPlayerGame, root: Observation, action: Action, seed: int) -> BranchOutcome:
    branch = deepcopy(before)
    focal = root.player_id
    initial_own_score = root.own_victory_points
    rivals = {p.player_id: p.victory_points for p in root.players if p.player_id != focal}
    last_turn = root.context.turn_number + len(root.players)
    focal_policy = PublicTurnPlannerPolicy()
    rival_policy = HeuristicPolicy()
    decision_counts: Counter = Counter()
    steal_counts: Counter = Counter()
    feasible = own_point = rival_point = matching_play = False
    reached = completed = False
    draw = None
    rolls = []
    steps = 0
    view = root
    while True:
        turn = view.context.turn_number
        if action.kind == "ROLL":
            branch._rng_state = random.Random(_key(seed, 0, turn)).getstate()
        elif action.kind == "MOVE_ROBBER" and action.partner is not None:
            steal = steal_counts[turn]
            steal_counts[turn] += 1
            branch._rng_state = random.Random(_key(seed, 1, turn, steal)).getstate()

        result = branch.step(action)
        steps += 1
        if result.truncated:
            raise RuntimeError("paired branch truncated before its outcome boundary")
        view = public_forecast_view(result.observation)
        if action.kind == "ROLL":
            roll = next(event.count for event in reversed(view.events) if event.kind == "DICE_ROLL")
            rolls.append((turn, roll))
        if steps == 1 and action.kind == BUY:
            if view.player_id != focal:
                raise ValueError("BUY must leave the buyer as actor, including at terminal VP")
            changes = [
                i for i, (a, b) in enumerate(zip(root.development, view.development)) if b > a
            ]
            draw = DEVELOPMENT_CARDS[changes[0]] if len(changes) == 1 else None
            if draw is None:
                raise ValueError("BUY did not add one development card to the focal hand")
        own_point |= branch._actual_vp()[focal] > initial_own_score
        rival_point |= any(
            p.victory_points > rivals[p.player_id] for p in view.players if p.player_id in rivals
        )
        reached |= view.context.turn_number >= last_turn
        completed |= view.context.turn_number > last_turn
        if result.terminated or completed:
            break

        if view.player_id == focal:
            if post_roll_decision(view):
                feasible |= point_opportunity(view) != NONE
            action = focal_policy.act(view)
            matching_play |= draw in _PLAY and action.kind == _PLAY[draw]
        else:
            context = (view.context.turn_number, view.player_id)
            ordinal = decision_counts[context]
            decision_counts[context] += 1
            rival_policy.rng.seed(_key(seed, 2, *context, ordinal))
            action = rival_policy.act(view)
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("continuation must select the original action from its own legal menu")

    return BranchOutcome(
        feasible or own_point,
        own_point,
        rival_point,
        result.winner is not None and result.winner != focal,
        result.winner == focal,
        reached,
        completed,
        draw,
        matching_play,
        tuple(rolls),
        steps,
    )


def paired_outcomes(
    before: FourPlayerGame, root: Observation, indices: tuple[int, ...], seed: int
) -> tuple[BranchOutcome, ...]:
    require_corrected_game(before)
    if (
        not post_roll_decision(root)
        or len(indices) < 2
        or len(indices) != len(set(indices))
        or not all(type(i) is int and 0 <= i < len(root.legal_actions) for i in indices)
        or root.legal_actions[indices[0]].kind != END
        or any(root.legal_actions[i].kind not in (TRADE, BUY) for i in indices[1:])
        or public_forecast_view(before.observe()) != root
    ):
        raise ValueError("paired roots must be exact current corrected-post-roll menu actions")
    outcomes = tuple(_branch(before, root, root.legal_actions[i], seed) for i in indices)
    for a, b in combinations(outcomes, 2):
        if any(x != y for x, y in zip(a.dice, b.dice)):
            raise ValueError("corresponding branch dice were not coupled")
    return outcomes


def capture_board(board: int, seat: int, replicates: int = REPLICATES) -> dict:
    """One clustered corrected session with fixed candidate-family quotas."""
    env = corrected_game()
    view = env.reset(seed=board)
    require_corrected_game(env)
    raw = PublicTurnPlannerPolicy()
    rivals = {i: HeuristicPolicy(board + 31 + i) for i in range(len(view.players)) if i != seat}
    cases = []
    counts: Counter = Counter()
    previous_turn = None
    for _ in range(env.max_steps):
        view = public_forecast_view(view)
        if view.player_id == seat:
            action = raw.act(view)
            if post_roll_decision(view) and view.context.turn_number != previous_turn:
                previous_turn = view.context.turn_number
                indices = candidate_indices(view)
                if indices:
                    kinds = tuple(view.legal_actions[i].kind for i in indices[1:])
                    if any(counts[kind] < CASES_PER_KIND for kind in kinds):
                        seeds = tuple(
                            _key(board, view.context.version, r) for r in range(replicates)
                        )
                        outcomes = tuple(
                            paired_outcomes(env, view, indices, seed) for seed in seeds
                        )
                        cases.append(
                            {
                                "observation": observation_to_dict(view),
                                "indices": indices,
                                "seeds": seeds,
                                "outcomes": tuple(
                                    tuple(asdict(o) for o in row) for row in outcomes
                                ),
                            }
                        )
                        counts.update(kinds)
                        if all(counts[kind] >= CASES_PER_KIND for kind in (TRADE, BUY)):
                            break
        else:
            action = rivals[view.player_id].act(view)
        result = env.step(action)
        if result.terminated or result.truncated:
            break
        view = result.observation
    return {"board": board, "seat": seat, "decisions_seen": env.version, "cases": cases}


def model_inputs(view: Observation, indices: tuple[int, ...]) -> np.ndarray:
    """Paired predictors from exact menu actions and player-visible aggregates."""
    view = public_forecast_view(view)
    recipes = _geometry_recipes(view, view.player_id)
    initial_gap = min(_deficits(view.hand, recipes), default=6)
    per_roll = _per_roll(view, view.player_id)
    expected = tuple(
        sum((6 - abs(7 - roll)) * row[i] / 36 for roll, row in enumerate(per_roll, 2))
        for i in range(5)
    )
    rivals = tuple(p for p in view.players if p.player_id != view.player_id)
    output = []
    for i in indices[1:]:
        after = _project_root(view, view.legal_actions[i]).hand
        gap = min(_deficits(after, recipes), default=6)
        effective_gap = min(
            (
                sum(max(0, c - h - 4 * e) for c, h, e in zip(cost, after, expected))
                for cost in recipes
            ),
            default=6,
        )
        output.append(
            (
                initial_gap,
                gap - initial_gap,
                effective_gap,
                len(recipes),
                sum(view.hand),
                sum(after) - sum(view.hand),
                sum(expected),
                view.own_victory_points,
                max(p.victory_points for p in rivals),
                sum(p.resource_count for p in rivals),
                sum(p.development_count for p in rivals),
            )
        )
    return np.asarray(output, dtype=np.float64)


def rank_metrics(labels, predictions) -> dict:
    """Score each measured preference and the regret of the selected exact action."""
    if len(labels) != len(predictions) or not labels:
        raise ValueError("label and prediction menus must match")
    selected = max(range(len(predictions)), key=lambda i: predictions[i])
    ordered = credit = 0
    for i, j in combinations(range(len(labels)), 2):
        difference = labels[i] - labels[j]
        if abs(difference) <= 1e-12:
            continue
        prediction = predictions[i] - predictions[j]
        ordered += 1
        credit += 0.5 if abs(prediction) <= 1e-12 else float(difference * prediction > 0.0)
    return {
        "selected": selected,
        "regret": max(labels) - labels[selected],
        "ordered_pairs": ordered,
        "pair_credit": credit,
    }
