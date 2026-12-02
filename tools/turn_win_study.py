"""Replay known route regressions and census a separate corrected-engine panel."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import copy, deepcopy
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
import torch

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.contracts import Action
from colonist_rl.race_to_ten import RaceToTenPolicy
from colonist_rl.simulator import corrected_game, require_corrected_game
from colonist_rl.training import _MatchDriver
from colonist_rl.turn_win_search import TurnWinPolicy

_SEEDS = tuple(range(169010000, 169010012))
_MODES = {"search": (True, False), "follow": (False, True), "combined": (True, True)}
_BUILD_KINDS = {"BUILD_CITY", "BUILD_SETTLEMENT", "BUILD_ROAD", "PLAY_KNIGHT_CARD"}


def _write(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _action(view, selected):
    if not any(selected is action for action in view.legal_actions):
        raise ValueError("policy did not return an original legal action")
    return selected


def _driver(seed, seat):
    action_seed = (seed * 4 + seat) % (2**63)
    random.seed(action_seed)
    np.random.seed(action_seed % (2**32))
    torch.manual_seed(action_seed)
    env = corrected_game(cache_observations=True)
    env.reset(seed=seed)
    require_corrected_game(env)
    return _MatchDriver(env, seat, seed, (), opponent_lineup=("heuristic",) * 3)


def _step(driver, action):
    result = driver.step(action)
    driver.env.observe(driver.learner)
    return result


def _policy(mode, parent=None):
    if mode == "parent":
        return RaceToTenPolicy()
    search, follow = _MODES[mode]
    return TurnWinPolicy(parent, search=search, follow_through=follow)


def _until_turn_end(driver, policy, first_choice=None):
    root = driver.view
    turn = root.context.turn_number
    result, choices = None, []
    while driver.view.context.turn_number == turn:
        view = driver.view
        if view.player_id != driver.learner:
            break
        start = perf_counter()
        choice = (
            first_choice
            if not choices and first_choice is not None
            else (policy.decide(view) if isinstance(policy, TurnWinPolicy) else policy.rank(view))
        )
        elapsed = (perf_counter() - start) * 1000
        selected = choice.action
        if not choices and first_choice is not None:
            # A cloned replay has equivalent menu values and distinct objects.
            selected = next(a for a in view.legal_actions if a == selected)
        action = _action(view, selected)
        result = _step(driver, action)
        choices.append(
            {
                "action": asdict(action),
                "reason": choice.reason,
                "nodes": getattr(choice, "nodes", None),
                "search_status": getattr(choice, "search_status", None),
                "decide_ms": elapsed if choices or first_choice is None else None,
                "version": view.context.version,
                "after_vp": driver.env.observe(driver.learner).own_victory_points,
            }
        )
        if result.terminated or result.truncated:
            break
    return {
        "same_turn_win": bool(result and result.terminated and result.winner == driver.learner),
        "winner": result.winner if result else None,
        "steps": choices,
    }


def _pilot_case(job):
    case, trace = job
    driver = _driver(case["board_seed"], case["seat"])
    teacher = RaceToTenPolicy()
    while driver.env.version < case["version"]:
        view = driver.view
        action = (
            _action(view, teacher.act(view))
            if view.player_id == driver.learner
            else driver.opponent_action()
        )
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise ValueError("pilot game ended before its audited decision")
    view = driver.view
    if json.loads(json.dumps(observation_to_dict(view))) != trace["before"]:
        raise ValueError("pilot observation differs from the reviewed public state")
    modes = {mode: _until_turn_end(deepcopy(driver), _policy(mode)) for mode in ("parent", *_MODES)}
    if [row["action"] for row in modes["parent"]["steps"]] != [
        asdict(Action(**step["action"])) for step in case["actual"]
    ]:
        raise ValueError("baseline action sequence differs from the corrected replay")
    return {
        "case": case["case"],
        "board_seed": case["board_seed"],
        "seat": case["seat"],
        "version": case["version"],
        "backend": driver.env.backend_version,
        "arms": modes,
    }


def _run_pilot(pilot, out, workers):
    audit = json.loads((pilot / "winning-route-audit.json").read_text())
    key = json.loads((pilot / "review-key.json").read_text())
    jobs = [(case, key[case["case"]]["trace"]) for case in audit["cases"]]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_pilot_case, jobs))
    _write(
        out / "pilot.json",
        {
            "audit_sha256": hashlib.sha256(
                (pilot / "winning-route-audit.json").read_bytes()
            ).hexdigest(),
            "results": results,
        },
    )
    print(
        {
            case["case"]: {k: v["same_turn_win"] for k, v in case["arms"].items()}
            for case in results
        },
        flush=True,
    )


class _CachedTeacher:
    """Reuse the baseline choice for observational ablation timing and census."""

    choice = None
    used = False

    def rank(self, view):
        self.used = True
        return self.choice

    def act(self, view):
        return self.rank(view).action


def _check_route(driver, route):
    clone = deepcopy(driver.env)
    initial = clone.observe()
    for proposed in route:
        view = clone.observe()
        if (
            view.context.turn_number != initial.context.turn_number
            or view.player_id != initial.player_id
        ):
            return "turn_changed"
        action = next((action for action in view.legal_actions if action == proposed), None)
        if action is None:
            return "illegal_step"
        step = clone.step(action)
        if step.terminated:
            return "win" if step.winner == initial.player_id else "wrong_winner"
        if step.truncated:
            return "truncated"
    return "no_win"


def _finish_game(driver, policy, first=None):
    selected = None if first is None else first.action
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        if selected is not None:
            action = next(action for action in view.legal_actions if action == selected)
            selected = None
        elif view.player_id == driver.learner:
            action = _action(view, policy.act(view))
        else:
            action = driver.opponent_action()
        result = _step(driver, action)
    return _game_row(driver, result)


def _game_row(driver, result):
    return {
        "winner": result.winner,
        "won": result.terminated and result.winner == driver.learner,
        "terminated": result.terminated,
        "truncated": result.truncated,
        "steps": driver.env.version,
    }


def _census_board(job):
    seed, out = job
    teacher = RaceToTenPolicy()
    audit, opportunities, per_seat = Counter(), [], []
    latency, eligible_latency = (
        {arm: [] for arm in ("parent", *_MODES)},
        {arm: [] for arm in ("parent", *_MODES)},
    )
    for seat in range(4):
        driver = _driver(seed, seat)
        observed = _CachedTeacher()
        policies = {mode: _policy(mode, observed) for mode in _MODES}
        treated = {}
        changed_turns = set()
        result = None
        while result is None or not (result.terminated or result.truncated):
            view = driver.view
            if view.player_id != seat:
                result = _step(driver, driver.opponent_action())
                continue

            start = perf_counter()
            baseline = teacher.rank(view)
            baseline_ms = (perf_counter() - start) * 1000
            latency["parent"].append(baseline_ms)
            action = _action(view, baseline.action)
            observed.choice = baseline
            near_ten = view.own_victory_points + 3 >= view.rules.victory_points
            eligible = (
                near_ten and view.context.kind in ("TURN", "PLAY_TURN") and view.context.has_rolled
            )
            if eligible:
                eligible_latency["parent"].append(baseline_ms)
                audit["postroll_near_ten"] += 1

            choices = {"parent": baseline}
            for mode, policy in policies.items():
                observed.used = False
                start = perf_counter()
                choice = policy.decide(view)
                decision_ms = (perf_counter() - start) * 1000 + baseline_ms * observed.used
                latency[mode].append(decision_ms)
                if eligible:
                    eligible_latency[mode].append(decision_ms)
                _action(view, choice.action)
                choices[mode] = choice
                if choice.search_status != "not_searched":
                    audit[f"{mode}:{choice.search_status}"] += 1
                if choice.route:
                    audit[f"{mode}:{choice.reason}"] += 1

            # Audit immediate options independently using the corrected engine,
            # even in phases where the enclosing layer defers to its parent.
            if near_ten and view.context.turn_owner == seat:
                candidates = [root for root in view.legal_actions if root.kind in _BUILD_KINDS]
                audit["immediate_actions_checked"] += len(candidates)
                wins = [root for root in candidates if _check_route(driver, (root,)) == "win"]
                if wins:
                    audit["immediate_decisions"] += 1
                    for mode, choice in choices.items():
                        if choice.action not in wins:
                            audit[f"{mode}:missed_immediate"] += 1

            proved = {
                choice.route
                for mode, choice in choices.items()
                if mode != "parent" and len(choice.route) > 1
            }
            for route in proved:
                status = _check_route(driver, route)
                audit["multi_action_proofs_checked"] += 1
                if status != "win":
                    raise ValueError(
                        f"invalid proof on {seed}/{seat}/{driver.env.version}: {status}"
                    )

            changed = [mode for mode, choice in choices.items() if choice.action is not action]
            if changed:
                audit["changed_decisions"] += 1
                turn = view.context.turn_number
                if turn not in changed_turns:
                    changed_turns.add(turn)
                    replays = {}
                    for mode, choice in choices.items():
                        context_policy = teacher if mode == "parent" else copy(policies[mode])
                        if mode != "parent":
                            context_policy.parent = teacher
                        replays[mode] = _until_turn_end(deepcopy(driver), context_policy, choice)
                    opportunities.append(
                        {
                            "seat": seat,
                            "version": view.context.version,
                            "turn": turn,
                            "points": view.own_victory_points,
                            "changed": changed,
                            "arms": replays,
                        }
                    )
                for mode in changed:
                    if mode not in treated:
                        policy = copy(policies[mode])
                        policy.parent = teacher
                        treated[mode] = _finish_game(deepcopy(driver), policy, choices[mode])
            result = _step(driver, action)
        base = _game_row(driver, result)
        per_seat.append(
            {
                "seat": seat,
                "arms": {"parent": base, **{mode: treated.get(mode, base) for mode in _MODES}},
                "replayed_after_change": sorted(treated),
            }
        )
    board = {
        "board_seed": seed,
        "backend": driver.env.backend_version,
        "census": dict(audit),
        "changed_opportunities": opportunities,
        "games": per_seat,
        "latency_ms": latency,
        "postroll_near_ten_latency_ms": eligible_latency,
    }
    _write(Path(out) / f"board-{seed}.json", board)
    return board


def _paired_interval(per_board_deltas):
    rng = random.Random(169010)
    draws = sorted(
        mean(rng.choices(per_board_deltas, k=len(per_board_deltas))) for _ in range(10000)
    )
    return [draws[250], draws[9749]]


def _latency(values):
    values.sort()
    return {
        "samples": len(values),
        "median": float(np.median(values)) if values else None,
        "p95": float(np.percentile(values, 95)) if values else None,
        "max": max(values, default=None),
    }


def _run_holdout(out, workers):
    start = perf_counter()
    source = Path(__file__).resolve().parents[1] / "src/colonist_rl/planner/turn_win_search.py"
    proof_source_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    boards = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_census_board, [(seed, out) for seed in _SEEDS]):
            boards.append(row)
            print(
                row["board_seed"],
                row["census"].get("multi_action_proofs_checked", 0),
                "multi-action proofs",
                len(row["changed_opportunities"]),
                "changed turns",
                flush=True,
            )

    if hashlib.sha256(source.read_bytes()).hexdigest() != proof_source_sha256:
        raise ValueError("proof source changed during the holdout")
    audit = sum((Counter(board["census"]) for board in boards), Counter())
    opportunities = [row for board in boards for row in board["changed_opportunities"]]
    games = [game for board in boards for game in board["games"]]
    arms = ("parent", *_MODES)
    if len(games) != 4 * len(_SEEDS) or any(
        not game["arms"][arm]["terminated"] or game["arms"][arm]["truncated"]
        for arm in arms
        for game in games
    ):
        raise ValueError("holdout requires complete all-seat corrected-game blocks")
    if any(audit[f"{arm}:missed_immediate"] for arm in arms):
        raise ValueError("holdout missed an independently checked immediate win")
    deltas = {
        arm: [
            mean(
                game["arms"][arm]["won"] - game["arms"]["parent"]["won"] for game in board["games"]
            )
            for board in boards
        ]
        for arm in _MODES
    }
    changed_winner_boards = {
        arm: sum(
            any(
                game["arms"][arm]["winner"] != game["arms"]["parent"]["winner"]
                for game in board["games"]
            )
            for board in boards
        )
        for arm in _MODES
    }
    result = {
        "boards": list(_SEEDS),
        "backend": boards[0]["backend"],
        "proof_source_sha256": proof_source_sha256,
        "census": dict(audit),
        "matched_games_per_arm": len(games),
        "corrected_suffix_games_replayed": dict(
            Counter(arm for game in games for arm in game["replayed_after_change"])
        ),
        "boards_with_changed_opportunities": sum(
            bool(row["changed_opportunities"]) for row in boards
        ),
        "changed_opportunities": len(opportunities),
        "same_turn_conversions_on_changed_opportunities": {
            arm: sum(row["arms"][arm]["same_turn_win"] for row in opportunities) for arm in arms
        },
        "wins": {arm: sum(game["arms"][arm]["won"] for game in games) for arm in arms},
        "boards_with_any_final_winner_change": changed_winner_boards,
        "zero_change_one_sided_95_upper_by_board": {
            arm: 1 - 0.05 ** (1 / len(boards))
            for arm, count in changed_winner_boards.items()
            if count == 0
        },
        "win_rate_deltas_vs_parent": {arm: mean(values) for arm, values in deltas.items()},
        "board_deltas_vs_parent": deltas,
        "board_bootstrap_95_intervals": {
            arm: _paired_interval(values) for arm, values in deltas.items()
        },
        "estimated_decision_latency_ms": {
            category: {
                arm: _latency([value for row in boards for value in row[category][arm]])
                for arm in arms
            }
            for category in ("latency_ms", "postroll_near_ten_latency_ms")
        },
        "wall_seconds": perf_counter() - start,
    }
    _write(out / "holdout.json", result)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("pilot", "holdout"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pilot", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.role == "pilot":
        if args.pilot is None:
            parser.error("pilot replay requires --pilot")
        _run_pilot(args.pilot, args.out, args.workers)
    else:
        _run_holdout(args.out, args.workers)


if __name__ == "__main__":
    main()
