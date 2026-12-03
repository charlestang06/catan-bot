"""Evaluate paired terminal rollouts at the two four-player settlement placements."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.imitation import _preserve_rng
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.opening_position_value import opening_slate, setup_stage
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import (
    OPPONENT_TABLES,
    SETUP_PROMPTS,
    ChanceTape,
    finish_game,
    new_match,
)
from tools.race_teacher_study import _interval

TABLES = (*OPPONENT_TABLES, "v8")


@dataclass(frozen=True)
class Settings:
    worlds: int = 2
    candidates: int = 2
    table: str = "heuristics"
    seed: int = 20261203

    def __post_init__(self):
        if self.worlds < 1 or self.candidates < 1 or self.table not in TABLES:
            raise ValueError("need positive world and candidate counts and a supported table")


def _match(board, seat, table):
    if table != "v8":
        return new_match(board, seat, table)
    driver = new_match(board, seat, "heuristics")
    driver.policies = {rival: PlannerPolicy() for rival in driver.policies}
    return driver


def _decision(driver, actor):
    view = driver.view
    policy = actor if view.player_id == driver.learner else driver.policies[view.player_id]
    return policy.act(view)


def _planning_root(board, seat, table, prefix, world_seed, expected_view):
    """Rebuild from public setup actions. No live driver or future RNG enters search."""
    driver = _match(board, seat, table)
    actor = PlannerPolicy()
    tape = ChanceTape(world_seed, driver, reuse_observations=True)
    for player, policy in driver.policies.items():
        if isinstance(policy, HeuristicPolicy):
            policy.rng.seed(_key(world_seed, 3, player))
    for player, kind, target in prefix:
        view = driver.view
        if view.context.kind not in SETUP_PROMPTS or player != view.player_id:
            raise ValueError("public prefix disagrees with the simulated setup")
        _decision(driver, actor)  # advance policy memory on this player's public view
        move = next(a for a in view.legal_actions if (a.kind, a.target) == (kind, target))
        tape.step(driver, view, move)
    if driver.view != expected_view or setup_stage(driver.view) is None:
        raise ValueError("replayed setup did not reproduce the acting player's view")
    actor.act(driver.view)  # the real policy is queried before a settlement override too
    return driver, actor, tape


def _check_rolls(left, right):
    if any(a != b for a, b in zip(left, right)):
        raise ValueError("candidate games diverged on a shared turn's dice")


@_preserve_rng()
def search_placement(board, view, prefix, incumbent, settings):
    stage = setup_stage(view)
    if stage is None:
        raise ValueError("search requires a four-player settlement placement")
    slate = opening_slate(view, incumbent, include_remaining=settings.candidates > 4)
    candidates = [option.action for option in slate[: settings.candidates]]
    assert candidates[0] is incumbent
    seat = view.player_id
    results = []
    wins = [0] * len(candidates)
    for index in range(settings.worlds):
        # Search and evaluation use disjoint seed domains, even on identical boards.
        world_seed = _key(settings.seed, 1, board, seat, stage, index)
        root = _planning_root(board, seat, settings.table, prefix, world_seed, view)
        winners = []
        longest_rolls = ()
        for column, candidate in enumerate(candidates):
            branch, actor, tape = deepcopy(root)
            branch_view = branch.view
            action = next(a for a in branch_view.legal_actions if a == candidate)
            tape.step(branch, branch_view, action)
            outcome = finish_game(branch, actor, tape)
            _check_rolls(longest_rolls, outcome["rolls"])
            if len(outcome["rolls"]) > len(longest_rolls):
                longest_rolls = outcome["rolls"]
            winners.append(outcome["winner"])
            wins[column] += outcome["won"]
        results.append({"world_seed": world_seed, "winners": winners})
    # A tie keeps the earliest candidate, including the incumbent in column zero.
    best = max(range(len(candidates)), key=wins.__getitem__)
    return candidates[best], {
        "stage": stage,
        "candidate_sites": [a.target for a in candidates],
        "focal_wins": wins,
        "selected_site": candidates[best].target,
        "worlds": results,
    }


def _play_arm(board, seat, settings, eval_seed, *, search):
    driver = _match(board, seat, settings.table)
    actor = PlannerPolicy()
    tape = ChanceTape(eval_seed, driver, reuse_observations=True)
    prefix, decisions = [], []
    while (view := driver.view).context.kind in SETUP_PROMPTS:
        action = _decision(driver, actor)
        if search and view.player_id == seat and setup_stage(view) is not None:
            action, record = search_placement(board, view, prefix, action, settings)
            decisions.append(record)
        prefix.append((view.player_id, action.kind, action.target))
        tape.step(driver, view, action)
    if len(prefix) != 16 or (search and len(decisions) != 2):
        raise ValueError("incomplete four-player snake draft")
    outcome = finish_game(driver, actor, tape)
    row = {
        "setup": prefix,
        **{k: outcome[k] for k in ("winner", "focal_vp", "steps", "trace_sha256")},
    }
    return row, outcome["rolls"], decisions


def play_pair(job):
    board, seat, settings = job
    # The all-v8 table shares its evaluation tapes with the frozen neural opening study.
    eval_seed = (
        _key(settings.seed, board, seat)
        if settings.table == "v8"
        else _key(settings.seed, 0, board, seat)
    )
    baseline, baseline_rolls, _ = _play_arm(board, seat, settings, eval_seed, search=False)
    searched, searched_rolls, decisions = _play_arm(board, seat, settings, eval_seed, search=True)
    _check_rolls(baseline_rolls, searched_rolls)
    if baseline["setup"] == searched["setup"] and baseline != searched:
        raise ValueError("identical openings must reproduce identical evaluation games")
    return {
        "board": board,
        "seat": seat,
        "evaluation_seed": eval_seed,
        "baseline": baseline,
        "search": searched,
        "decisions": decisions,
    }


def summarize(rows):
    boards = sorted({r["board"] for r in rows})
    expected = {(board, seat) for board in boards for seat in range(4)}
    if (
        not rows
        or len(rows) != len(expected)
        or {(r["board"], r["seat"]) for r in rows} != expected
    ):
        raise ValueError("paired inference requires a complete four-seat block per board")
    diffs = {board: 0 for board in boards}
    baseline_wins = search_wins = gained = lost = rollouts = changed = 0
    for row in rows:
        baseline = row["baseline"]["winner"] == row["seat"]
        search = row["search"]["winner"] == row["seat"]
        delta = search - baseline
        baseline_wins += baseline
        search_wins += search
        gained += delta == 1
        lost += delta == -1
        diffs[row["board"]] += delta
        for decision in row["decisions"]:
            rollouts += len(decision["candidate_sites"]) * len(decision["worlds"])
            changed += decision["candidate_sites"][0] != decision["selected_site"]
    return {
        "boards": len(boards),
        "games_per_arm": len(rows),
        "baseline_wins": baseline_wins,
        "search_wins": search_wins,
        "gained": gained,
        "lost": lost,
        "board_net_wins": [{"board": b, "delta": diffs[b]} for b in boards],
        "paired_win_rate_difference": mean(diffs.values()) / 4,
        "board_bootstrap_95_interval": _interval(list(diffs.values())) if len(boards) > 1 else None,
        "terminal_search_rollouts": rollouts,
        "changed_placements": changed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-board", type=int, default=426120000)
    parser.add_argument("--boards", type=int, default=1)
    parser.add_argument("--worlds", type=int, default=2)
    parser.add_argument("--candidates", type=int, default=2)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--table", choices=TABLES, default="heuristics")
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.boards, args.worlds, args.candidates, args.workers) < 1 or args.first_board < 0:
        parser.error("counts must be positive and board seeds must be nonnegative")
    settings = Settings(args.worlds, args.candidates, args.table, args.seed)
    boards = range(args.first_board, args.first_board + args.boards)
    jobs = [(board, seat, settings) for board in boards for seat in range(4)]
    if args.workers > 1:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(args.workers, len(jobs)), initializer=_configure_worker
            ) as pool,
        ):
            rows = list(pool.map(play_pair, jobs))
    else:
        rows = list(map(play_pair, jobs))
    report = {
        "method": "four-player paired terminal rollouts at both focal settlement placements",
        "policy": PlannerPolicy.identity,
        "engine": verify_engine_installation(),
        "corrected_topology": True,
        "settings": asdict(settings),
        "domestic_offers": False,
        "summary": summarize(rows),
        "assignments": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["summary"], allow_nan=False))


if __name__ == "__main__":
    main()
