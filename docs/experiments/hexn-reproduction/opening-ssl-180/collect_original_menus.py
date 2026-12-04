"""Recreate the original development and training decision menus for longer-SSL comparisons."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import torch

from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.seat_graph_opening_train import Batches, teacher_draft
from tools.seat_graph_study import runtime_identity

OUT = Path(__file__).resolve().parent


def main():
    docs = OUT.parents[2] / "docs/experiments/hexn-reproduction"
    baseline = json.loads((docs / "opening-repair-training.json").read_text())
    seed = baseline["configuration"]["seed"]
    torch.set_num_threads(1)
    assert runtime_identity() == baseline["runtime"]
    splits = baseline["splits"]
    boards = splits["train"] + splits["development"]
    cache = {"splits": splits, "seed": seed, "runtime": baseline["runtime"]}
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(4, initializer=_configure_worker) as pool,
    ):
        rows = []
        for i, draft in enumerate(pool.map(partial(teacher_draft, seed=seed), boards), start=1):
            assert len(draft) == 8
            rows.append(draft)
            if i % 32 == 0:
                print(f"Collected {i}/{len(boards)} boards", flush=True)
    boundary = len(splits["train"])
    for name, drafts in (("train", rows[:boundary]), ("development", rows[boundary:])):
        batch = Batches.build([row for draft in drafts for row in draft])
        assert int(batch.mask.sum()) == baseline[name + "_legal_candidates"]
        cache[name] = vars(batch)
    path = OUT / "original-menus.pt"
    tmp = path.with_suffix(".partial")
    torch.save(cache, tmp)
    tmp.replace(path)
    print("Cached", path, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
