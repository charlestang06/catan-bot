"""Replay a frozen 60-epoch prefix and extend its same AdamW and shuffling states."""

import argparse
import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import torch

from colonist_rl.settlement_graph import (
    MODEL_TYPE,
    SettlementGraphPolicy,
    load_opening_policy,
    weight_digest,
)
from tools.seat_graph_opening_train import Batches, evaluate, losses
from tools.seat_graph_study import runtime_identity

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
DOCS = ROOT / "docs/experiments/hexn-reproduction"
TOTAL = 180


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def save(model, name, epoch, metrics):
    path = OUT / (name + ".pt")
    tmp = path.with_suffix(".partial")
    torch.save(
        {"model_type": MODEL_TYPE, "width": model.width, "model_state": model.state_dict()}, tmp
    )
    tmp.replace(path)
    digest = weight_digest(model)
    load_opening_policy(path, expected_weights_sha256=digest)
    return {
        "epoch": epoch,
        "checkpoint": str(path.relative_to(ROOT)),
        "model_weights_sha256": digest,
        "checkpoint_sha256": file_hash(path),
        "development": metrics,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=("ssl", "off"))
    args = parser.parse_args()
    torch.set_num_threads(1)
    run = "long-" + args.arm
    baseline_name = (
        "opening-repair-training" if args.arm == "ssl" else "opening-repair-imitation-only"
    )
    baseline_path = DOCS / (baseline_name + ".json")
    baseline = json.loads(baseline_path.read_text())
    c = baseline["configuration"]
    weight = c["ssl_weight"]
    cache_path = OUT / "original-menus.pt"
    cache = torch.load(cache_path, map_location="cpu", weights_only=True)
    assert cache["runtime"] == baseline["runtime"] == runtime_identity()
    assert cache["splits"] == baseline["splits"] and cache["seed"] == c["seed"]
    train, dev = Batches(**cache["train"]), Batches(**cache["development"])
    start = perf_counter()

    torch.manual_seed(c["seed"])
    model = SettlementGraphPolicy(c["width"])
    metrics = train.metrics[train.mask]
    model.metric_mean.copy_(metrics.mean(0))
    model.metric_scale.copy_(metrics.std(0, unbiased=False).clamp_min(0.05))
    optimizer = torch.optim.AdamW(model.parameters(), lr=c["lr"], weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=c["epochs"], eta_min=c["lr"] / 10
    )
    gen = torch.Generator().manual_seed(c["seed"])
    initial = evaluate(model, dev)
    assert initial == baseline["initial_development"]
    best = None
    history = []
    prefix = None
    for epoch in range(1, TOTAL + 1):
        used_lr = optimizer.param_groups[0]["lr"]
        for ids in torch.randperm(len(train.teacher), generator=gen).split(c["batch"]):
            optimizer.zero_grad(set_to_none=True)
            imitation, production, _, _ = losses(model, train, ids)
            (imitation + weight * production).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5, error_if_nonfinite=True)
            optimizer.step()
        if epoch <= c["epochs"]:
            schedule.step()
        else:
            assert used_lr == c["lr"] / 10
        measurement = evaluate(model, dev)
        rank = (measurement["v8_top1"], -measurement["imitation_nll"])
        if best is None or rank > best:
            best = rank
            best_epoch = epoch
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        if epoch <= c["epochs"]:
            assert {"epoch": epoch, **measurement} == baseline["development_history"][epoch - 1], (
                epoch
            )
        history.append({"epoch": epoch, "learning_rate": used_lr, **measurement})
        if epoch == c["epochs"]:
            prefix_model = deepcopy(model)
            prefix_model.load_state_dict(best_state)
            prefix_hash = weight_digest(prefix_model)
            assert prefix_hash == baseline["model_weights_sha256"]
            assert best_epoch == baseline["selected_epoch"]
            prefix = {
                "published_selected_epoch": best_epoch,
                "selected_model_weights_sha256": prefix_hash,
                "last_model_weights_sha256": weight_digest(model),
                "matched_development_epochs": epoch,
                "continuation_lr": optimizer.param_groups[0]["lr"],
            }
            print(
                f"{run}: matched all {epoch} development rows and selected weight digest {prefix_hash}",
                flush=True,
            )
        if epoch % 20 == 0:
            print(
                f"{run}: epoch {epoch}/{TOTAL}; agreement {rank[0]:.1%}; RMSE {measurement['production_rmse_cards_per_36_by_resource']:.4f}",
                flush=True,
            )
    final = save(model, run + "-final", TOTAL, history[-1])
    model.load_state_dict(best_state)
    selected = save(model, run + "-selected", best_epoch, history[best_epoch - 1])
    report = {
        "model_type": MODEL_TYPE,
        "method": "Exact reproduction of the original 60 epochs, followed by 120 additional epochs in the same process with a fixed terminal cosine learning rate. The all-epoch development selection rule is also evaluated.",
        "arm": args.arm,
        "configuration": {
            **c,
            "epochs": TOTAL,
            "prefix_epochs": c["epochs"],
            "continuation_lr": c["lr"] / 10,
            "adamw_weight_decay": 1e-4,
            "clip_norm": 5,
        },
        "selection": baseline["selection"],
        "prefix": prefix,
        "runtime": runtime_identity(),
        "splits": baseline["splits"],
        "training_receipt": str(baseline_path.relative_to(ROOT)),
        "training_receipt_sha256": file_hash(baseline_path),
        "original_menus_sha256": file_hash(cache_path),
        "experiment_runner_sha256": file_hash(Path(__file__)),
        "train_legal_candidates": int(train.mask.sum()),
        "development_legal_candidates": int(dev.mask.sum()),
        "optimizer_updates": TOTAL * ((len(train.teacher) + c["batch"] - 1) // c["batch"]),
        "initial_development": initial,
        "final": final,
        "selected": selected,
        "development_history": history,
        "elapsed_training_seconds": round(perf_counter() - start, 2),
    }
    path = OUT / (run + "-training.json")
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)
    print(
        f"{run}: final and selected artifacts complete at epoch {TOTAL} and {best_epoch}",
        flush=True,
    )


if __name__ == "__main__":
    main()
