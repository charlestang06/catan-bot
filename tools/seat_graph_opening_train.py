"""Distill stock v8 opening choices and learn per-candidate resource production."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from colonist_rl.contracts import RESOURCES
from colonist_rl.settlement_graph import (
    MODEL_TYPE,
    OpeningMenu,
    SettlementGraphPolicy,
    load_opening_policy,
    opening_menu,
    weight_digest,
)
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.seat_graph_study import draft, runtime_identity


def teacher_draft(board: int, *, seed: int):
    decisions = draft(board, 0, seed)[3]
    return [(opening_menu(row.view), row.index) for row in decisions]


@dataclass
class Batches:
    metrics: torch.Tensor
    tiles: torch.Tensor
    targets: torch.Tensor
    mask: torch.Tensor
    teacher: torch.Tensor

    @classmethod
    def build(cls, rows: list[tuple[OpeningMenu, int]]):
        count = len(rows)
        longest = max(len(menu.metrics) for menu, _ in rows)
        mask = torch.zeros(count, longest, dtype=torch.bool)
        metrics = torch.zeros(count, longest, rows[0][0].metrics.shape[-1])
        tiles = torch.zeros(count, longest, 6, dtype=torch.long)
        targets = torch.zeros(count, longest, len(RESOURCES))
        labels = torch.empty(count, dtype=torch.long)
        for i, (menu, index) in enumerate(rows):
            n = len(menu.metrics)
            if not 0 <= index < n:
                raise ValueError("teacher chose outside the legal menu")
            mask[i, :n] = True
            metrics[i, :n] = torch.from_numpy(menu.metrics)
            tiles[i, :n] = torch.from_numpy(menu.tiles)
            targets[i, :n] = torch.from_numpy(menu.pips)
            labels[i] = index
        return cls(metrics, tiles, targets, mask, labels)


def losses(net, data, indices):
    valid = data.mask[indices]
    out = net.score(data.metrics[indices], data.tiles[indices])
    logits = out.logits.masked_fill(~valid, float("-inf"))
    imitation = F.cross_entropy(logits, data.teacher[indices])
    per_candidate = ((out.production_pips - data.targets[indices]) / 5).square().mean(-1)
    # Each real menu contributes one vote, regardless of the number of sites.
    ssl = ((per_candidate * valid).sum(-1) / valid.sum(-1)).mean()
    return imitation, ssl, logits, out.production_pips


@torch.no_grad()
def evaluate(net, data):
    sums = dict.fromkeys(("imitation_nll", "correct", "pips", "teacher_pips", "missing_wheat"), 0.0)
    squared = count = 0
    for ix in torch.arange(len(data.teacher)).split(32):
        nll, _, logits, predicted = losses(net, data, ix)
        chosen = logits.argmax(-1)
        pips = data.targets[ix, chosen]
        sums["imitation_nll"] += float(nll) * len(ix)
        sums["correct"] += int((chosen == data.teacher[ix]).sum())
        sums["pips"] += float(pips.sum())
        sums["teacher_pips"] += float(data.targets[ix, data.teacher[ix]].sum())
        sums["missing_wheat"] += int((pips[:, RESOURCES.index("WHEAT")] == 0).sum())
        errors = (predicted - data.targets[ix])[data.mask[ix]]
        squared += float(errors.square().sum())
        count += errors.numel()
    n = len(data.teacher)
    return {
        "roots": n,
        "v8_top1": sums["correct"] / n,
        "imitation_nll": sums["imitation_nll"] / n,
        "production_rmse_cards_per_36_by_resource": (squared / count) ** 0.5,
        "mean_gross_pips_after_choice_on_teacher_roots": sums["pips"] / n,
        "teacher_mean_gross_pips_on_same_roots": sums["teacher_pips"] / n,
        "roots_with_zero_wheat_after_choice": int(sums["missing_wheat"]),
    }


def train(train_data, dev_data, args):
    torch.manual_seed(args.seed)
    model = SettlementGraphPolicy(args.width)
    metrics = train_data.metrics[train_data.mask]
    model.metric_mean.copy_(metrics.mean(0))
    model.metric_scale.copy_(metrics.std(0, unbiased=False).clamp_min(0.05))
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.epochs, eta_min=args.lr / 10
    )
    generator = torch.Generator().manual_seed(args.seed)
    initial = evaluate(model, dev_data)
    best = None
    history = []
    for epoch in range(1, args.epochs + 1):
        for indices in torch.randperm(len(train_data.teacher), generator=generator).split(
            args.batch
        ):
            optimizer.zero_grad(set_to_none=True)
            imitation, ssl, _, _ = losses(model, train_data, indices)
            (imitation + args.ssl_weight * ssl).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=5, error_if_nonfinite=True)
            optimizer.step()
        schedule.step()
        development = evaluate(model, dev_data)
        rank = (development["v8_top1"], -development["imitation_nll"])
        if best is None or rank > best:
            best = rank
            best_epoch = epoch
            best_weights = {name: x.detach().clone() for name, x in model.state_dict().items()}
        history.append({"epoch": epoch, **development})
        if epoch % 10 == 0:
            print(f"epoch {epoch}: development v8 agreement {rank[0]:.1%}", flush=True)
    model.load_state_dict(best_weights)
    return model.eval(), {
        "initial_development": initial,
        "selected_epoch": best_epoch,
        "train": evaluate(model, train_data),
        "development": history[best_epoch - 1],
        "development_history": history,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-base", type=int, default=426150000)
    parser.add_argument("--train-boards", type=int, default=128)
    parser.add_argument("--dev-base", type=int, default=426151000)
    parser.add_argument("--dev-boards", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--width", type=int, default=48)
    parser.add_argument("--lr", type=float, default=0.003)
    parser.add_argument("--ssl-weight", type=float, default=1.0)
    parser.add_argument(
        "--checkpoint", type=Path, default=Path("runs/hexn-reproduction/opening-repair/model.pt")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (
        min(args.train_boards, args.dev_boards, args.workers, args.epochs, args.batch, args.width)
        < 1
    ):
        parser.error("counts must be positive")
    if min(args.train_base, args.dev_base) < 0 or not np.isfinite(args.lr) or args.lr <= 0:
        parser.error("board IDs must be nonnegative and lr finite and positive")
    if not np.isfinite(args.ssl_weight) or args.ssl_weight < 0:
        parser.error("SSL weight must be finite and nonnegative")
    train_boards = list(range(args.train_base, args.train_base + args.train_boards))
    dev_boards = list(range(args.dev_base, args.dev_base + args.dev_boards))
    if set(train_boards).intersection(dev_boards):
        parser.error("board splits overlap")
    if args.output.resolve() == args.checkpoint.resolve():
        parser.error("training report and checkpoint require different files")
    torch.set_num_threads(1)
    jobs = train_boards + dev_boards
    collect = partial(teacher_draft, seed=args.seed)
    if args.workers == 1:
        boards = [collect(board) for board in jobs]
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(args.workers, len(jobs)), initializer=_configure_worker
            ) as pool,
        ):
            boards = []
            for board_rows in pool.map(collect, jobs):
                boards.append(board_rows)
                if len(boards) % 16 == 0:
                    print(f"collected {len(boards)}/{len(jobs)} drafts", flush=True)
    train_data = Batches.build([r for board in boards[: len(train_boards)] for r in board])
    dev_data = Batches.build([r for board in boards[len(train_boards) :] for r in board])
    model, stats = train(train_data, dev_data, args)
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {"model_type": MODEL_TYPE, "width": args.width, "model_state": model.state_dict()}
    torch.save(checkpoint, args.checkpoint)
    digest = weight_digest(model)
    load_opening_policy(args.checkpoint, expected_weights_sha256=digest)
    location = args.checkpoint.resolve()
    recorded_path = (
        location.relative_to(Path.cwd()) if location.is_relative_to(Path.cwd()) else location.name
    )
    report = {
        "model_type": MODEL_TYPE,
        "checkpoint": str(recorded_path),
        "model_weights_sha256": digest,
        "checkpoint_sha256": hashlib.sha256(args.checkpoint.read_bytes()).hexdigest(),
        "runtime": runtime_identity(),
        "teacher": "public-planner-v8 in four seats throughout the snake draft",
        "selection": "Highest development top-one teacher agreement, then lowest development cross-entropy",
        "splits": {"train": train_boards, "development": dev_boards},
        "train_legal_candidates": int(train_data.mask.sum()),
        "development_legal_candidates": int(dev_data.mask.sum()),
        "configuration": {
            key: getattr(args, key)
            for key in ("width", "epochs", "batch", "lr", "seed", "ssl_weight")
        },
        **stats,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(stats["development"]), flush=True)


if __name__ == "__main__":
    main()
