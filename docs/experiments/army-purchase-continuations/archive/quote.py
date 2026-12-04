"""Reprice the six archived Army roots from a clean stock export, using public views."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[3]
CANDIDATE = Path("docs/experiments/army-purchase-continuations")
PRIOR = Path("docs/experiments/largest-army-race/positions")
STOCK = "262e7104"
BOARDS = (998614002, 998614014, 998614025, 998614067, 998614088, 998614098)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_rows(path):
    with gzip.open(path, "rt") as f:
        return list(map(json.loads, f))


def receipt(root):
    """Verify tracked runtime Python against the commit, even in a source export."""
    head = (
        subprocess.check_output(["git", "-C", str(CHECKOUT), "rev-parse", STOCK]).decode().strip()
    )
    tree = subprocess.check_output(
        ["git", "-C", str(CHECKOUT), "ls-tree", "-rz", head, "--", "src", "tools"]
    ).split(b"\0")
    manifest = []
    for entry in tree:
        if not entry:
            continue
        head_info, raw_path = entry.split(b"\t")
        path = raw_path.decode()
        if not path.endswith(".py"):
            continue
        data = (root / path).read_bytes()
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob != head_info.decode().split()[2]:
            raise ValueError(f"runtime differs from {head} at {path}")
        manifest.append([path, digest(data)])
    lock = json.loads((root / CANDIDATE / "candidate-lock.json").read_bytes())
    for name, expected in lock.items():
        assert digest((root / CANDIDATE / name).read_bytes()) == expected
    return {
        "stock_commit": head,
        "stock_python_files": len(manifest),
        "stock_python_manifest_sha256": digest(
            json.dumps(manifest, separators=(",", ":")).encode()
        ),
        "candidate_lock": lock,
        "records_sha256": {
            name: digest((root / PRIOR / name).read_bytes())
            for name in ("screen.jsonl.gz", "quotes.jsonl.gz", "pairs.jsonl.gz", "summary.json")
        },
        "quote_script_sha256": digest(Path(__file__).read_bytes()),
        "schedule": BOARDS,
    }


def quote(job):
    root, row, prior = job
    sys.path[:0] = [str(root / "src"), str(root)]
    import torch

    torch.set_num_threads(1)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass  # Reused worker already set inter-op thread count.
    spec = importlib.util.spec_from_file_location(
        "archive_locked_candidate", root / CANDIDATE / "candidate.py"
    )
    model = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = model
    spec.loader.exec_module(model)
    from colonist_rl.adapters.observation_io import view_from_dict

    view = view_from_dict(row["observation"])
    start = time.monotonic()
    prediction = model.price_continuation(view, row["target"], row["price"], prior["price"])
    result = {
        "board": row["board"],
        "field": row["field"],
        "seat": row["seat"],
        "target": row["target"],
        "turn": view.context.turn_number,
        "root_holder": prior["root_holder"],
        "leaders": prior["leaders"],
        "observation_sha256": digest(
            json.dumps(row["observation"], sort_keys=True, separators=(",", ":")).encode()
        ),
        "released_buy_card": row["price"]["buy_card"],
        "prior_army_buy_card": prior["price"]["buy_card"],
        "elapsed_seconds": time.monotonic() - start,
        "quote": asdict(prediction),
    }
    assert prediction.evaluated and prediction.worlds == model.PAIRS
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-root", type=Path, required=True)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    root = args.stock_root.resolve()
    checks = receipt(root)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "source.json").write_text(json.dumps(checks, indent=2) + "\n")
    quotes = {
        r["board"]: r
        for r in read_rows(root / PRIOR / "quotes.jsonl.gz")
        if r["price"]["evaluated"]
    }
    assert set(quotes) == set(BOARDS)
    jobs = [
        (root, r, quotes[r["board"]])
        for r in read_rows(root / PRIOR / "screen.jsonl.gz")
        if r["board"] in quotes
    ]
    assert sorted(r["board"] for _, r, _ in jobs) == list(BOARDS)
    with ProcessPoolExecutor(args.workers) as pool:
        pending = [pool.submit(quote, job) for job in jobs]
        for task in as_completed(pending):
            row = task.result()
            out = args.out / f"quote-{row['board']}.json"
            out.write_text(json.dumps(row, indent=2) + "\n")
            print(f"{row['board']} {row['elapsed_seconds']:.1f}s", flush=True)


if __name__ == "__main__":
    main()
