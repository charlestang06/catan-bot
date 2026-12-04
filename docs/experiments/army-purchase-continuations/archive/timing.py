"""Independently repeat the archived vertex-39 quote with CPU and wall clocks."""

import argparse
import importlib.util
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

from quote import CANDIDATE, HERE, PRIOR, digest, read_rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-root", type=Path, required=True)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    root = args.stock_root.resolve()
    sys.path[:0] = [str(root / "src"), str(root)]
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    spec = importlib.util.spec_from_file_location(
        "archive_timing_candidate", root / CANDIDATE / "candidate.py"
    )
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    from colonist_rl.adapters.observation_io import view_from_dict

    b = 998614025
    row = next(r for r in read_rows(root / PRIOR / "screen.jsonl.gz") if r["board"] == b)
    q = next(r for r in read_rows(root / PRIOR / "quotes.jsonl.gz") if r["board"] == b)
    view = view_from_dict(row["observation"])
    cpu, wall = time.process_time(), time.monotonic()
    price = m.price_continuation(view, row["target"], row["price"], q["price"])
    cpu, wall = time.process_time() - cpu, time.monotonic() - wall
    output = {
        "board": b,
        "target": row["target"],
        "pairs": price.worlds,
        "cpu_seconds": cpu,
        "wall_seconds": wall,
        "quote_sha256": digest(
            json.dumps(asdict(price), separators=(",", ":"), sort_keys=True).encode()
        ),
        "script_sha256": digest(Path(__file__).read_bytes()),
    }
    (args.out / "timing.json").write_text(json.dumps(output, indent=2) + "\n")
    print(output, flush=True)


if __name__ == "__main__":
    main()
