"""Matched sensitivity control for the immediate-win check in portfolio specialists."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from colonist_rl.board import RulesConfig
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.strategy_controller import _immediate_win
from tools.incumbent_turn_proof_study import _audit_route, _paired_outcomes
from tools.race_teacher_study import _sha, _source
from tools.turn_win_study import _action, _driver, _write

SEEDS = tuple(range(169170100, 169170112))
_ARMS = ("raw", "raw_with_proof")
_SETUP = frozenset(("BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD"))


def _guard(view):
    context = view.context
    if (
        len(view.legal_actions) > 1
        and view.rules == RulesConfig.standard()
        and context.kind in ("TURN", "PLAY_TURN")
        and context.actor == context.turn_owner
    ):
        return _immediate_win(view)
    return None


def _game(seed, seat, *, use_guard):
    driver = _driver(seed, seat)
    raw = PublicTurnPlannerPolicy()
    focal_trace, full_trace, setup, checked = [], [], [], []
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        version = view.context.version
        if view.player_id == seat:
            raw_action = view.legal_actions[0] if len(view.legal_actions) == 1 else raw.act(view)
            guarded = _guard(view) if use_guard else None
            action = _action(view, guarded if guarded is not None else raw_action)
            if guarded is not None:
                audit = _audit_route(driver.env, (guarded,))
                if audit["status"] != "win":
                    raise ValueError(f"invalid portfolio guard win on {seed}/{seat}/{version}")
                checked.append(
                    {
                        "version": version,
                        "turn": view.context.turn_number,
                        "has_rolled": view.context.has_rolled,
                        "known_vp_before": view.own_victory_points,
                        "selected": asdict(guarded),
                        "raw": asdict(raw_action),
                        "changed": guarded is not raw_action,
                        "engine": audit,
                    }
                )
            if view.context.kind in _SETUP:
                setup.append((version, asdict(action)))
            focal_trace.append((version, len(view.legal_actions), asdict(action)))
        else:
            action = driver.opponent_action()
        full_trace.append((view.player_id, action))
        result = driver.step(action)
        if view.player_id == seat:
            driver.env.observe(seat)

    if (
        not result.terminated
        or result.truncated
        or result.winner is None
        or driver.offers
        or driver.trade_responses
        or len(setup) != 4
    ):
        raise ValueError(f"unexpected game endpoint or setup audit on {seed}/{seat}")
    return (
        {
            "winner": result.winner,
            "won": result.winner == seat,
            "terminated": result.terminated,
            "truncated": result.truncated,
            "offers": driver.offers,
            "trade_responses": driver.trade_responses,
            "victory_points": driver.env._actual_vp()[seat],
            "steps": driver.env.version,
            "winning_turn": view.context.turn_number,
            "focal_trace_sha256": _sha(focal_trace),
            "setup_actions": setup,
            "engine_checked_guard_actions": checked,
        },
        full_trace,
    )


def _compare(seed, seat, raw, treatment, raw_trace, treatment_trace):
    if raw["setup_actions"] != treatment["setup_actions"]:
        raise ValueError(f"focal setups differ on {seed}/{seat}")
    changed = [row for row in treatment["engine_checked_guard_actions"] if row["changed"]]
    if not changed:
        if raw_trace != treatment_trace or raw["winner"] != treatment["winner"]:
            raise ValueError(f"outcome changed without a guard override on {seed}/{seat}")
        return
    (opportunity,) = changed
    index = opportunity["version"]
    if (
        raw_trace[:index] != treatment_trace[:index]
        or raw_trace[index][0] != seat
        or treatment_trace[index][0] != seat
        or asdict(raw_trace[index][1]) != opportunity["raw"]
        or asdict(treatment_trace[index][1]) != opportunity["selected"]
        or treatment["steps"] != index + 1
        or not treatment["won"]
    ):
        raise ValueError(f"first exact-action disagreement failed on {seed}/{seat}")
    opportunity["raw_won_same_turn"] = raw["won"] and raw["winning_turn"] == opportunity["turn"]


def _board(job):
    seed, out = job
    games = []
    for seat in range(4):
        raw, raw_trace = _game(seed, seat, use_guard=False)
        treatment, treatment_trace = _game(seed, seat, use_guard=True)
        _compare(seed, seat, raw, treatment, raw_trace, treatment_trace)
        games.append({"seat": seat, "raw": raw, "raw_with_proof": treatment})
    board = {"seed": seed, "games": games}
    _write(Path(out) / f"board-{seed}.json", board)
    return board


def _summary(boards):
    games = [game for board in boards for game in board["games"]]
    checked = [
        item for game in games for item in game["raw_with_proof"]["engine_checked_guard_actions"]
    ]
    changed = [item for item in checked if item["changed"]]
    return {
        "games_per_arm": len(games),
        "board_seeds": [board["seed"] for board in boards],
        "wins": {arm: sum(game[arm]["won"] for game in games) for arm in _ARMS},
        "paired": _paired_outcomes(boards),
        "engine_checked_guard_actions": len(checked),
        "exact_changed_actions": len(changed),
        "pre_roll_changes": sum(not row["has_rolled"] for row in changed),
        "same_turn_wins_on_changes": {
            "raw": sum(row["raw_won_same_turn"] for row in changed),
            "raw_with_proof": len(changed),
        },
    }


def _fingerprint():
    return {
        "source": _source(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def run(out, workers):
    started = perf_counter()
    source = _fingerprint()
    out.mkdir(parents=True, exist_ok=False)
    _write(
        out / "intent.json",
        {
            "role": "secondary_sensitivity_control",
            "board_seeds": SEEDS,
            "focal_seats": list(range(4)),
            "raw": "OpeningPortfolio(raw) equivalent forced-action shortcut and raw planner",
            "raw_with_proof": "Raw plus strategy_controller._immediate_win under specialist conditions",
            "opponents": ("heuristic",) * 3,
            "no_offers": True,
            "backend": corrected_game().backend_version,
            "topology_sha256": topology_shim_sha256(),
            "standard_rules": asdict(RulesConfig.standard()),
            "source_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "workers": workers,
            **source,
        },
    )
    boards = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_board, ((seed, out) for seed in SEEDS)):
            boards.append(row)
            print(f"board {row['seed']} complete", flush=True)
    if [row["seed"] for row in boards] != list(SEEDS) or source != _fingerprint():
        raise ValueError("source or matched board schedule changed")
    result = _summary(boards)
    result["wall_seconds"] = perf_counter() - started
    _write(out / "result.json", result)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)


def verify_archive(out, archive):
    fields = (
        "winner",
        "won",
        "terminated",
        "truncated",
        "offers",
        "trade_responses",
        "victory_points",
        "steps",
        "focal_trace_sha256",
    )
    receipts = {}
    for seed in SEEDS:
        name = f"board-{seed}.json"
        path = archive / name
        archived = json.loads(path.read_text())
        raw = {row["seat"]: row for row in archived if row["arm"] == "raw"}
        local = json.loads((out / name).read_text())
        if sorted(raw) != list(range(4)) or sorted(game["seat"] for game in local["games"]) != list(
            range(4)
        ):
            raise ValueError(f"incomplete raw archive on {seed}")
        for game in local["games"]:
            row = raw[game["seat"]]
            for field in fields:
                if row[field] != game["raw"][field]:
                    raise ValueError(f"archived raw differs on {seed}/{game['seat']}: {field}")
            if row["opening"]["setup_actions"] != game["raw"]["setup_actions"]:
                raise ValueError(f"archived setup differs on {seed}/{game['seat']}")
        receipts[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    _write(
        out / "archive-parity.json",
        {
            "verified_raw_games": len(SEEDS) * 4,
            "verified_fields": (*fields, "setup_actions"),
            "archive_board_sha256": receipts,
        },
    )
    print(f"Compared all {len(SEEDS) * 4} raw trajectories to the original archive", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--verify-archive", type=Path)
    args = parser.parse_args()
    if args.verify_archive is None:
        run(args.out, args.workers)
    else:
        verify_archive(args.out, args.verify_archive)


if __name__ == "__main__":
    main()
