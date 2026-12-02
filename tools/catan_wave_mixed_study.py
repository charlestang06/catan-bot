"""Compare the raw planner and its turn prover across two fixed tables."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import permutations
from pathlib import Path
from statistics import mean, quantiles
from time import perf_counter

from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.strategy_controller import StrategyPolicy
from colonist_rl.turn_win_search import TurnWinPolicy
from tools.race_teacher_study import _interval
from tools.turn_win_study import _action, _check_route, _driver, _step, _write

SEEDS = tuple(range(169120000, 169120016))
TABLES = ("heuristics", "mixed")
ARMS = ("raw", "solver")
MIXED_ORDERS = tuple(permutations(("heuristic", "finish", "expansion")))


class PortfolioOpponent:
    def __init__(self, goal):
        self.policy = StrategyPolicy(goal)
        self.memory = None

    def act(self, view):
        action, self.memory = self.policy.act(view, self.memory, deterministic=True)
        return action


def opponent_order(seed, seat, table):
    """Return clockwise roles starting after the focal player."""
    if table == "heuristics":
        return ("heuristic",) * 3
    if table == "mixed":
        return MIXED_ORDERS[((seed - SEEDS[0]) * 4 + seat) % len(MIXED_ORDERS)]
    raise ValueError(f"unknown table {table}")


def _p95(times):
    return (
        quantiles(times, n=100, method="inclusive")[94]
        if len(times) > 1
        else next(iter(times), None)
    )


def _game(seed, seat, table, arm):
    driver = _driver(seed, seat)
    order = opponent_order(seed, seat, table)
    for offset, role in enumerate(order, start=1):
        if role != "heuristic":
            driver.policies[(seat + offset) % 4] = PortfolioOpponent(role)

    raw = PublicTurnPlannerPolicy()
    solver = TurnWinPolicy(raw) if arm == "solver" else None
    times = []
    near_win_times = []
    proofs = Counter()
    changes = []
    result = None
    while result is None or not (result.terminated or result.truncated):
        view = driver.view
        if view.player_id != seat:
            result = _step(driver, driver.opponent_action())
            continue
        start = perf_counter()
        decision = solver.decide(view) if solver is not None else None
        action = _action(view, decision.action if decision is not None else raw.act(view))
        elapsed = (perf_counter() - start) * 1000
        times.append(elapsed)
        if view.own_victory_points >= 8:
            near_win_times.append(elapsed)
        if decision is not None and decision.route:
            proof_result = _check_route(driver, decision.route)
            if proof_result != "win":
                raise ValueError(f"proof failed on {seed}/{seat}/{table}: {proof_result}")
            proofs[decision.reason] += 1
            original = raw.act(view)
            if original != action:
                changes.append(
                    {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "own_vp": view.own_victory_points,
                        "original": asdict(original),
                        "chosen": asdict(action),
                        "route": [asdict(step) for step in decision.route],
                        "reason": decision.reason,
                    }
                )
        result = _step(driver, action)
    if not result.terminated or result.truncated or result.winner is None or driver.offers:
        raise ValueError(f"expected a resolved game without offers on {seed}/{seat}/{table}/{arm}")
    return {
        "board": seed,
        "seat": seat,
        "table": table,
        "arm": arm,
        "clockwise_opponents": order,
        "backend": driver.env.backend_version,
        "winner": result.winner,
        "final_vp": driver.env.observe(seat).own_victory_points,
        "decisions": len(times),
        "p95_ms": _p95(times),
        "near_win_decisions": len(near_win_times),
        "near_win_p95_ms": _p95(near_win_times),
        "verified_proofs": dict(proofs),
        "changes": changes,
    }


def _paired_seat(job):
    seed, seat = job
    return [_game(seed, seat, table, arm) for table in TABLES for arm in ARMS]


def _contrast(deltas):
    return {
        "net_wins": sum(deltas),
        "difference": sum(deltas) / (4 * len(deltas)),
        "board_bootstrap_95": _interval(deltas),
        "board_deltas": deltas,
    }


def summarize(rows, seeds=SEEDS):
    expected = {
        (seed, seat, table, arm)
        for seed in seeds
        for seat in range(4)
        for table in TABLES
        for arm in ARMS
    }
    keyed = {(r["board"], r["seat"], r["table"], r["arm"]): r for r in rows}
    if len(rows) != len(expected) or set(keyed) != expected:
        raise ValueError("expected one complete matched panel per table")
    tables = {}
    deltas = {}
    for table in TABLES:
        arms = {}
        for arm in ARMS:
            games = [keyed[(seed, seat, table, arm)] for seed in seeds for seat in range(4)]
            proofs = Counter()
            for game in games:
                if tuple(game["clockwise_opponents"]) != opponent_order(
                    game["board"], game["seat"], table
                ):
                    raise ValueError("game has opponents outside the declared schedule")
                proofs.update(game["verified_proofs"])
            arms[arm] = {
                "games": len(games),
                "wins": sum(r["winner"] == r["seat"] for r in games),
                "mean_final_vp": mean(r["final_vp"] for r in games),
                "mean_game_p95_ms": mean(r["p95_ms"] for r in games),
                "near_win_decisions": sum(r["near_win_decisions"] for r in games),
                "mean_game_near_win_p95_ms": mean(
                    r["near_win_p95_ms"] for r in games if r["near_win_p95_ms"] is not None
                )
                if any(r["near_win_decisions"] for r in games)
                else None,
                "verified_proofs": dict(proofs),
                "changed_actions": sum(len(r["changes"]) for r in games),
            }
        board_deltas = []
        flips = Counter()
        for seed in seeds:
            delta = 0
            for seat in range(4):
                raw, solver = (keyed[(seed, seat, table, arm)]["winner"] == seat for arm in ARMS)
                delta += int(solver) - int(raw)
                flips["loss_to_win" if solver else "win_to_loss"] += int(raw != solver)
            board_deltas.append(delta)
        deltas[table] = board_deltas
        tables[table] = {
            "arms": arms,
            "flips": dict(flips),
            "solver_minus_raw": _contrast(board_deltas),
        }
    return {
        "boards": list(seeds),
        "tables": tables,
        "change_in_solver_advantage": _contrast(
            [mixed - heuristics for mixed, heuristics in zip(deltas["mixed"], deltas["heuristics"])]
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    file = Path(__file__).resolve()
    root = file.parents[1]
    files = (
        file,
        root / "src/colonist_rl/planner/public_turn_planner.py",
        root / "src/colonist_rl/strategy_controller.py",
        root / "src/colonist_rl/planner/turn_win_search.py",
        root / "src/colonist_rl/simulator.py",
        root / "src/colonist_rl/training.py",
        root / "tools/race_teacher_study.py",
        root / "tools/turn_win_study.py",
        root / "uv.lock",
    )
    _write(
        args.out / "protocol.json",
        {
            "board_seeds": SEEDS,
            "arms": ARMS,
            "opponents": {"heuristics": ("heuristic",) * 3, "mixed": MIXED_ORDERS},
            "rotation": "all four focal seats; mixed permutations cycle by board index * 4 + seat",
            "rules": "standard, corrected topology, no domestic offers",
            "files": {
                str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in files
            },
        },
    )
    rows = []
    with (
        (args.out / "games.jsonl").open("x") as log,
        ProcessPoolExecutor(max_workers=args.workers) as pool,
    ):
        for batch in pool.map(_paired_seat, ((seed, seat) for seed in SEEDS for seat in range(4))):
            for row in batch:
                log.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
            log.flush()
            rows.extend(batch)
            if len(rows) % 32 == 0:
                print(f"{len(rows)} of {len(SEEDS) * 16} games finished", flush=True)
    summary = summarize(rows)
    _write(args.out / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
