"""Evaluate frozen SeatGraph settlement policies at matched four-player v8 tables."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
from itertools import product
from pathlib import Path

import torch

from colonist_rl.planner import PlannerPolicy
from colonist_rl.seat_graph import SeatGraphPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.race_teacher_study import _interval
from tools.seat_graph_study import (
    matched_results,
    parameter_digest,
    play,
    runtime_identity,
    shared_rolls,
)

ARMS = ("stock", "ssl_off", "ssl_on")


@lru_cache(maxsize=2)
def frozen_model(path, tag, expected_weights):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["ssl"] != (tag == "ssl_on"):
        raise ValueError(f"{tag} does not match its training objective")
    model = SeatGraphPolicy(hidden_size=checkpoint["hidden_size"])
    model.load_state_dict(checkpoint["model_state"])
    if parameter_digest(model) != expected_weights:
        raise ValueError(f"{path} has different weights from the supplied training report")
    return model.eval()


def assignment(job, *, seed, checkpoints):
    board, focal = job
    row = {"board": board, "focal": focal}
    longest_rolls = ()
    for tag in ARMS:
        model = frozen_model(*checkpoints[tag]) if tag in checkpoints else None
        episode = play(board, focal, seed, model=model)
        shared_rolls(longest_rolls, episode.rolls)
        if len(episode.rolls) > len(longest_rolls):
            longest_rolls = episode.rolls
        row[tag + "_winner"] = episode.winner
        row[tag + "_sites"] = [
            decision.view.legal_actions[decision.index].target
            for decision in episode.decisions
            if decision.view.player_id == focal
        ]
    return row


def summarize(rows):
    boards = {r["board"] for r in rows}
    keys = {(r["board"], r["focal"]) for r in rows}
    if not boards or len(rows) != len(keys) or keys != set(product(boards, range(4))):
        raise ValueError("Every board requires one completed assignment per focal seat")
    wins = {arm: sum(r[arm + "_winner"] == r["focal"] for r in rows) for arm in ARMS}
    comparisons = matched_results(rows)
    for result in comparisons.values():
        differences = list(result["net_wins_by_board"].values())
        result["paired_difference_pp"] = 100 * sum(differences) / len(rows)
        result["board_bootstrap_95_pp"] = (
            [100 * x for x in _interval(differences)] if len(boards) > 1 else None
        )
    return {"games_per_arm": len(rows), "wins": wins, "comparisons": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=int, default=426133000)
    parser.add_argument("--boards", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--checkpoint-dir", type=Path, default=Path("runs/hexn-reproduction/seat-graph-pilot")
    )
    parser.add_argument(
        "--training-report",
        type=Path,
        default=Path("docs/experiments/hexn-reproduction/seat-graph-pilot.json"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.workers, args.boards) < 1 or args.base < 0:
        parser.error("workers and boards must be positive and base nonnegative")
    training = json.loads(args.training_report.read_text())
    boards = list(range(args.base, args.base + args.boards))
    if any(set(boards).intersection(split) for split in training["splits"].values()):
        parser.error("fresh boards must be disjoint from all splits in the training report")
    checkpoints, hashes = {}, {}
    for tag in ARMS[1:]:
        path = args.checkpoint_dir / f"{tag}.pt"
        weights = training["training"][tag]["model_weights_sha256"]
        checkpoints[tag] = (path, tag, weights)
        hashes[tag] = {
            "model_weights_sha256": weights,
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    match = partial(assignment, seed=args.seed, checkpoints=checkpoints)
    jobs = list(product(boards, range(4)))
    if args.workers == 1:
        torch.set_num_threads(1)
        rows = list(map(match, jobs))
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(args.workers, len(jobs)), initializer=_configure_worker
            ) as pool,
        ):
            rows = list(pool.map(match, jobs))
    result = {
        "policy": PlannerPolicy.identity,
        "protocol": "Three stock v8 opponents. Only the focal seat's two opening settlements vary. Stock v8 chooses all roads and later moves. Domestic offers disabled. Board, focal seat and chance streams matched across arms.",
        "board_seeds": boards,
        "chance_seed": args.seed,
        "runtime": runtime_identity(),
        "checkpoints": hashes,
        "summary": summarize(rows),
        "assignments": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result["summary"]))


if __name__ == "__main__":
    main()
