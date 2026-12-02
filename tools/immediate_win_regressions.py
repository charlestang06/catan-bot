"""Replay historical exact decisions and profile the previous maximum decision."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import io
import json
import pstats
from copy import copy, deepcopy
from dataclasses import asdict
from pathlib import Path
from time import perf_counter, process_time

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.turn_win_search import TurnWinDecision, TurnWinPolicy
from tools.immediate_win_ablation import _ProofArm
from tools.incumbent_turn_proof_study import _audit_route
from tools.turn_win_study import _action, _driver, _latency, _step, _write

_ROAD = (169110024, 2, 436)
_CARRY = (169110030, 1, 318)
_KNIGHTS = ((169110005, 1, 285), (169110026, 1, 369), (169110030, 0, 341))


def _replay_turn(driver, policy):
    branch = deepcopy(driver)
    initial = branch.view
    steps = []
    while (
        view := branch.view
    ).context.turn_number == initial.context.turn_number and view.player_id == initial.player_id:
        choice = (
            TurnWinDecision(policy.act(view), "raw")
            if isinstance(policy, PublicTurnPlannerPolicy)
            else policy.decide(view)
        )
        action = _action(view, choice.action)
        if choice.route and _audit_route(branch.env, choice.route)["status"] != "win":
            raise ValueError("historical replay encountered an invalid proof")
        result = _step(branch, action)
        steps.append(
            {
                "version": view.context.version,
                "action": asdict(action),
                "reason": choice.reason,
                "search_nodes": choice.nodes,
                "known_vp_after": branch.env.observe(initial.player_id).own_victory_points,
            }
        )
        if result.terminated or result.truncated:
            return {
                "same_turn_win": result.terminated and result.winner == initial.player_id,
                "steps": steps,
            }
    return {"same_turn_win": False, "steps": steps}


def _restore_raw(seed, seat, version):
    raw = PublicTurnPlannerPolicy()
    driver = _driver(seed, seat)
    while driver.env.version < version:
        view = driver.view
        action = (
            _action(view, raw.act(view)) if view.player_id == seat else driver.opponent_action()
        )
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise ValueError(f"raw replay ended before {seed}/{seat}/{version}")
    if driver.view.player_id != seat:
        raise ValueError("historical replay is not a focal decision")
    return driver


def _case(seed, seat, version):
    driver = _restore_raw(seed, seat, version)
    view = driver.view
    return {
        "seed": seed,
        "seat": seat,
        "version": version,
        "initial_view": observation_to_dict(view),
        "arms": {
            "raw": _replay_turn(driver, PublicTurnPlannerPolicy()),
            "immediate": _replay_turn(driver, _ProofArm("immediate")),
            "full": _replay_turn(driver, _ProofArm("full")),
            "previous_post_roll_full": _replay_turn(
                driver, TurnWinPolicy(PublicTurnPlannerPolicy())
            ),
        },
    }


def _check_cases(road, carry, knights):
    arms = road["arms"]
    if (
        arms["raw"]["steps"][0]["action"]["target"] != 48
        or arms["raw"]["same_turn_win"]
        or any(
            arms[arm]["steps"][0]["action"]["kind"] != "BUILD_ROAD"
            or arms[arm]["steps"][0]["action"]["target"] != 14
            or not arms[arm]["same_turn_win"]
            for arm in ("immediate", "full", "previous_post_roll_full")
        )
    ):
        raise ValueError("the historical road regression did not reproduce")
    arms = carry["arms"]
    if any(arms[arm]["same_turn_win"] for arm in ("raw", "immediate")):
        raise ValueError("the historical raw route consumed the expected carry opportunity")
    for arm in ("full", "previous_post_roll_full"):
        steps = arms[arm]["steps"]
        if not arms[arm]["same_turn_win"] or len(steps) != 3:
            raise ValueError("the historical carried proof did not win in three actions")
        city, trade, road_step = (step["action"] for step in steps)
        if (
            (city["kind"], city["target"]) != ("BUILD_CITY", 2)
            or (road_step["kind"], road_step["target"]) != ("BUILD_ROAD", 6)
            or trade["kind"] != "MARITIME_TRADE"
            or trade["give"] != (0, 0, 0, 4, 0)
            or trade["receive"] != (0, 1, 0, 0, 0)
        ):
            raise ValueError("the historical carried route changed")
    for case in knights:
        arms = case["arms"]
        if (
            case["initial_view"]["observation"]["context"]["has_rolled"]
            or any(
                arms[arm]["steps"][0]["action"]["kind"] != "ROLL"
                for arm in ("raw", "previous_post_roll_full")
            )
            or any(
                arms[arm]["steps"][0]["action"]["kind"] != "PLAY_KNIGHT_CARD"
                or not arms[arm]["same_turn_win"]
                or len(arms[arm]["steps"]) != 1
                for arm in ("immediate", "full")
            )
        ):
            raise ValueError("a historical pre-roll Knight regression did not reproduce")


def _prior_max(prior):
    maximum = (0.0, 0, 0, 0)
    for file in prior.glob("board-*.json"):
        board = json.loads(file.read_text())
        for game in board["games"]:
            latency = game["raw_with_proof"]["decision_latency_ms"]
            highest = max(latency)
            maximum = max(maximum, (highest, board["seed"], game["seat"], latency.index(highest)))
    return maximum


def _legacy_at_ordinal(seed, seat, index):
    policy = TurnWinPolicy(PublicTurnPlannerPolicy())
    driver = _driver(seed, seat)
    focal_index = 0
    while True:
        view = driver.view
        if view.player_id == seat:
            if focal_index == index:
                return view, policy
            action = _action(view, policy.act(view))
            focal_index += 1
        else:
            action = driver.opponent_action()
        result = _step(driver, action)
        if result.terminated or result.truncated:
            raise ValueError("legacy wrapper replay ended before the profiled decision")


def _time_call(view, decide, repeats):
    wall, cpu = [], []
    expected = None
    for _ in range(repeats):
        policy_call = decide()
        cpu_start, wall_start = process_time(), perf_counter()
        decision = policy_call(view)
        wall.append((perf_counter() - wall_start) * 1000)
        cpu.append((process_time() - cpu_start) * 1000)
        _action(view, decision.action)
        if expected is None:
            expected = decision
        elif decision != expected:
            raise ValueError("a repeated latency replay changed the selected action or proof")

    profiler = cProfile.Profile()
    profile_decision = profiler.runcall(decide(), view)
    if profile_decision != expected:
        raise ValueError("profiling changed the selected action or proof")
    report = io.StringIO()
    pstats.Stats(profiler, stream=report).strip_dirs().sort_stats("cumulative").print_stats(22)
    return {
        "choice": asdict(expected),
        "single_process_wall_ms": _latency(wall.copy()),
        "single_process_cpu_ms": _latency(cpu.copy()),
        "wall_ms_samples": wall,
        "cpu_ms_samples": cpu,
        "profile_top_cumulative": report.getvalue(),
    }


def _profile(prior, repeats):
    historical_ms, seed, seat, index = _prior_max(prior)
    if (seed, seat, index) != (169110014, 3, 73):
        raise ValueError("prior maximum decision does not match the historical run")
    view, legacy = _legacy_at_ordinal(seed, seat, index)
    raw = PublicTurnPlannerPolicy()
    timing = {
        "previous_post_roll_full": _time_call(view, lambda: copy(legacy).decide, repeats),
        "raw": _time_call(
            view, lambda: lambda view: TurnWinDecision(raw.act(view), "raw"), repeats
        ),
        "immediate": _time_call(view, lambda: _ProofArm("immediate").decide, repeats),
    }
    return {
        "role": "historical_latency_replay",
        "previous_wall_ms": historical_ms,
        "seed": seed,
        "seat": seat,
        "focal_decision_index_zero_based": index,
        "version": view.context.version,
        "prior_pending_proof": legacy._pending is not None,
        "initial_view": observation_to_dict(view),
        "repeats": repeats,
        "timing": timing,
        "reproduced_previous_max": max(timing["previous_post_roll_full"]["wall_ms_samples"])
        >= historical_ms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--prior", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=15)
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("repeats must be at least 2")
    args.out.mkdir(parents=True, exist_ok=False)
    road, carry = _case(*_ROAD), _case(*_CARRY)
    knights = [_case(*case) for case in _KNIGHTS]
    _check_cases(road, carry, knights)
    _write(
        args.out / "replays.json",
        {
            "role": "historical_regression",
            "road": road,
            "carry": carry,
            "pre_roll_knights": knights,
        },
    )
    profile = _profile(args.prior, args.repeats)
    profile["prior_board_journal_sha256"] = hashlib.sha256(
        (args.prior / f"board-{profile['seed']}.json").read_bytes()
    ).hexdigest()
    _write(args.out / "profile.json", profile)
    print(
        json.dumps(
            {name: data["single_process_wall_ms"] for name, data in profile["timing"].items()},
            indent=2,
            sort_keys=True,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
