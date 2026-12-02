"""Fresh no-offer comparison of the finish portfolio and the turn win prover."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.evaluation import evaluate_blocks
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.simulator import corrected_game
from colonist_rl.strategy_controller import StrategyPolicy
from colonist_rl.turn_win_search import TurnWinPolicy
from tools.race_teacher_study import _interval, _write

SEEDS = tuple(range(169050000, 169050012))
ARMS = ("raw", "heuristic", "finish", "finish_with_proof")
LINEUP = ("heuristic",) * 3
_ROOT = Path(__file__).resolve().parents[1]


class _FinishParent:
    def __init__(self, policy):
        self.policy = policy
        self.memory = None

    def act(self, view):
        action, self.memory = self.policy.act(view, self.memory)
        return action


class _Actor:
    def __init__(self, arm):
        self.arm = arm
        self.raw = PublicTurnPlannerPolicy()
        self.finish = StrategyPolicy("finish")
        self.reasons = Counter()

    def eval(self):
        return self

    def modules(self):
        return ()

    def act(self, view, memory=None, *, deterministic=True):
        if self.arm == "finish":
            action, memory = self.finish.act(view, memory, deterministic=deterministic)
        elif self.arm == "finish_with_proof":
            # The evaluator supplies new memory at each seat's game boundary.
            if memory is None:
                memory = TurnWinPolicy(_FinishParent(self.finish))
            choice = memory.decide(view)
            self.reasons[choice.reason] += 1
            action = choice.action
        else:
            action = self.raw.act(view)
        if not any(action is legal for legal in view.legal_actions):
            raise ValueError("focal action must be the exact current menu object")
        return action, memory


def _board(job):
    seed, out = job
    rows, choices = [], {}
    for arm in ARMS:
        actor = _Actor(arm) if arm != "heuristic" else None
        result = evaluate_blocks(
            actor,
            board_seeds=[seed],
            candidate="graph" if actor else "heuristic",
            opponent_lineup=LINEUP,
            corrected_topology=True,
            no_offers=True,
        )
        if result["resolved_games"] != 4:
            raise RuntimeError(f"incomplete board {seed} for {arm}")
        rows.extend({"arm": arm, **row} for row in result["outcomes"])
        if actor is not None and actor.reasons:
            choices[arm] = dict(actor.reasons)
    receipt = {"seed": seed, "games": rows, "proof_decision_reasons": choices}
    _write(Path(out) / f"board-{seed}.json", receipt)
    return receipt


def _source():
    return {
        str(file.relative_to(_ROOT)): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in (
            *sorted((_ROOT / "src/colonist_rl").rglob("*.py")),
            _ROOT / "uv.lock",
            Path(__file__).resolve(),
        )
    }


def run(out, workers, smoke):
    started = time.monotonic()
    seeds = (7,) if smoke else SEEDS
    file_hashes = _source()
    intent = {
        "schema": "colonist-rl.catan-wave-finalists/1",
        "role": "excluded_smoke" if smoke else "fresh_followup",
        "seeds": seeds,
        "arms": ARMS,
        "opponents": LINEUP,
        "no_offers": True,
        "workers": workers,
        "backend": corrected_game().backend_version,
        "topology_sha256": topology_shim_sha256(),
        "source_sha256": file_hashes,
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=_ROOT, text=True
        ).strip(),
    }
    out.mkdir(parents=True, exist_ok=False)
    _write(out / "intent.json", intent)
    boards = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for board in pool.map(_board, [(seed, out) for seed in seeds]):
            boards.append(board)
            print(
                f"{intent['role']} board {board['seed']} resolved {len(board['games'])} games",
                flush=True,
            )
    if file_hashes != _source():
        raise RuntimeError("finalist study source changed during gameplay")
    rows = [row for board in boards for row in board["games"]]
    summaries = {}
    for arm in ARMS:
        selected = [r for r in rows if r["arm"] == arm]
        summaries[arm] = {
            "wins": sum(r["won"] for r in selected),
            "games": len(selected),
            "mean_vp": sum(r["victory_points"] for r in selected) / len(selected),
            "mean_game_p95_ms": sum(r["decision_latency_ms_p95"] for r in selected) / len(selected),
        }
    pairs = (
        ("finish", "raw"),
        ("finish", "heuristic"),
        ("finish_with_proof", "finish"),
        ("finish_with_proof", "raw"),
        ("finish_with_proof", "heuristic"),
    )
    contrasts = {}
    for arm, control in pairs:
        deltas = [
            sum(row["won"] for row in board["games"] if row["arm"] == arm)
            - sum(row["won"] for row in board["games"] if row["arm"] == control)
            for board in boards
        ]
        contrasts[f"{arm}_minus_{control}"] = {
            "extra_wins": sum(deltas),
            "win_rate_difference": sum(deltas) / (4 * len(deltas)),
            "board_interval": _interval(deltas) if not smoke else None,
        }
    reasons = Counter()
    for board in boards:
        reasons.update(board["proof_decision_reasons"].get("finish_with_proof", {}))
    result = {
        "role": intent["role"],
        "boards": seeds,
        "games": len(rows),
        "arms": summaries,
        "paired_contrasts": contrasts,
        "proof_decision_reasons": dict(reasons),
        "elapsed_seconds": time.monotonic() - started,
    }
    _write(out / "result.json", result)
    print(json.dumps(result, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--workers", default=2, choices=(1, 2, 3), type=int)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, args.smoke)


if __name__ == "__main__":
    main()
