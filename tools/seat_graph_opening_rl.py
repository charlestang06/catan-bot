"""Fine-tune the cloned settlement policy on wins against three frozen v8 rivals."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import torch
from torch.nn import functional as F

from colonist_rl.planner.learned_settlement import SettlementOpeningPlanner
from colonist_rl.race_action_effects import _key
from colonist_rl.settlement_graph import (
    MODEL_TYPE,
    SettlementGraphPolicy,
    load_opening_policy,
    weight_digest,
)
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.hexn_openings import _match
from tools.joint_strategy_match import ChanceTape, finish_game
from tools.seat_graph_study import Decision, play, runtime_identity, shared_rolls


@dataclass
class Pair:
    board: int
    focal: int
    sampled_winner: int
    greedy_winner: int
    sampled: list[Decision]
    greedy_sites: list[int]


class SamplingOpener(SettlementOpeningPlanner):
    def __init__(self, model, sample_seed):
        super().__init__(model)
        self.sample_seed = sample_seed
        self.decisions = []

    @torch.no_grad()
    def choose_settlement(self, view):
        log_probs = self.opening_model(view).logits.log_softmax(0)
        rng = torch.Generator().manual_seed(_key(self.sample_seed, view.context.version))
        index = int(torch.multinomial(log_probs.exp(), 1, generator=rng))
        self.decisions.append(Decision(view, index, float(log_probs[index])))
        return view.legal_actions[index]


def collect_pair(job, *, model, seed):
    board, focal = job
    driver = _match(board, focal, "v8")
    tape = ChanceTape(_key(seed, board, focal), driver, reuse_observations=True)
    actor = SamplingOpener(model, _key(seed, 1, board, focal))
    sampled = finish_game(driver, actor, tape)
    greedy = play(board, focal, seed, model=model)
    shared_rolls(sampled["rolls"], greedy.rolls)
    rows = actor.decisions
    sites = [
        row.view.legal_actions[row.index].target
        for row in greedy.decisions
        if row.view.player_id == focal
    ]
    if len(rows) != 2 or len(sites) != 2:
        raise ValueError("a complete focal opening must contain two settlements")
    chosen = [row.view.legal_actions[row.index].target for row in rows]
    if chosen == sites and (sampled["winner"] != greedy.winner or sampled["rolls"] != greedy.rolls):
        raise ValueError("identical openings on the same chance tape produced different games")
    return Pair(board, focal, sampled["winner"], greedy.winner, rows, sites)


def collect_frozen_pair(job, *, weights, width, seed):
    # Send a small immutable snapshot to each worker. Passing live tensors
    # through a process queue can share storage with the optimizer.
    model = SettlementGraphPolicy(width)
    model.load_state_dict(torch.load(io.BytesIO(weights), map_location="cpu", weights_only=True))
    return collect_pair(job, model=model.eval(), seed=seed)


def update_batch(model, reference, optimizer, pairs, kl_weight):
    policy_terms, divergences, results = [], [], []
    for pair in pairs:
        won = int(pair.sampled_winner == pair.focal)
        greedy_won = int(pair.greedy_winner == pair.focal)
        # Both terms in the baseline are independent of the sampled action.
        advantage = won - 0.5 * (0.25 + greedy_won)
        samples = []
        for row in pair.sampled:
            log_probs = model(row.view).logits.log_softmax(0)
            selected = log_probs[row.index]
            if row.logp is None or not math.isclose(
                float(selected.detach()), row.logp, abs_tol=2e-5
            ):
                raise ValueError("policy changed since the opening action was sampled")
            with torch.no_grad():
                ref_log_probs = reference(row.view).logits.log_softmax(0)
            policy_terms.append(-advantage * selected)
            divergences.append(F.kl_div(log_probs, ref_log_probs, log_target=True, reduction="sum"))
            samples.append(row.view.legal_actions[row.index].target)
        results.append(
            {
                "board": pair.board,
                "focal": pair.focal,
                "sampled_winner": pair.sampled_winner,
                "greedy_winner": pair.greedy_winner,
                "sampled_sites": samples,
                "greedy_sites": pair.greedy_sites,
                "advantage": advantage,
            }
        )
    loss = torch.stack(policy_terms).mean()
    kl = torch.stack(divergences).mean()
    optimizer.zero_grad(set_to_none=True)
    (loss + kl_weight * kl).backward()
    norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 0.5, error_if_nonfinite=True)
    optimizer.step()
    return {
        "pairs": results,
        "sampled_actions": len(policy_terms),
        "policy_loss": float(loss.detach()),
        "reference_kl": float(kl.detach()),
        "gradient_norm": float(norm),
    }


def run(args):
    warm = json.loads(args.training_report.read_text())
    boards = list(range(args.base, args.base + args.boards))
    if any(set(boards).intersection(split) for split in warm["splits"].values()):
        raise ValueError("RL boards overlap the warmstart's training or development boards")
    paths = (args.training_report, args.warmstart, args.checkpoint, args.output)
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("checkpoint and report inputs and outputs must be separate files")
    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    reference = load_opening_policy(
        args.warmstart, expected_weights_sha256=warm["model_weights_sha256"]
    )
    reference.requires_grad_(False)
    model = deepcopy(reference).requires_grad_(True)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)
    updates = []
    with ExitStack() as context:
        if args.workers > 1:
            context.enter_context(_single_thread_environment())
            executor = context.enter_context(
                ProcessPoolExecutor(
                    max_workers=min(args.workers, args.batch), initializer=_configure_worker
                )
            )
            mapper = executor.map
        else:
            mapper = map
        for start in range(0, len(boards), args.batch):
            jobs = [(b, (b - args.base) % 4) for b in boards[start : start + args.batch]]
            # All trajectories in this batch finish before the model updates.
            buffer = io.BytesIO()
            torch.save(model.state_dict(), buffer)
            collect = partial(
                collect_frozen_pair, weights=buffer.getvalue(), width=model.width, seed=args.seed
            )
            pairs = list(mapper(collect, jobs))
            updates.append(update_batch(model, reference, optimizer, pairs, args.kl))
            print(
                f"Completed {start + len(pairs)}/{len(boards)} paired RL training games", flush=True
            )
    weights = weight_digest(model)
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"model_type": MODEL_TYPE, "width": model.width, "model_state": model.state_dict()},
        args.checkpoint,
    )
    load_opening_policy(args.checkpoint, expected_weights_sha256=weights)
    return {
        "method": "Focal-seat REINFORCE with half greedy same-tape and half fixed 1/4 baseline; KL to frozen warmstart.",
        "splits": {**warm["splits"], "rl_train": boards},
        "seed": args.seed,
        "warmstart_weights_sha256": warm["model_weights_sha256"],
        "model_type": MODEL_TYPE,
        "model_weights_sha256": weights,
        "checkpoint_sha256": hashlib.sha256(args.checkpoint.read_bytes()).hexdigest(),
        "runtime": runtime_identity(),
        "learning_rate": args.lr,
        "kl_weight": args.kl,
        "batch_size": args.batch,
        "updates": updates,
        "complete_games": 2 * len(boards),
        "focal_actions_sampled": 2 * len(boards),
        "opponents": "three stock v8 policies; all roads and post-draft actions use stock v8",
        "domestic_offers": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-report", type=Path, required=True)
    parser.add_argument("--warmstart", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base", type=int, default=426153000)
    parser.add_argument("--boards", type=int, default=16)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--lr", type=float, default=0.001)
    parser.add_argument("--kl", type=float, default=1.0)
    args = parser.parse_args()
    if min(args.workers, args.boards, args.batch) < 1 or args.base < 0:
        parser.error("board count, worker count and batch size must be positive, base nonnegative")
    if not math.isfinite(args.lr) or not math.isfinite(args.kl) or args.lr <= 0 or args.kl < 0:
        parser.error("learning rate must be positive and KL weight nonnegative")
    result = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
