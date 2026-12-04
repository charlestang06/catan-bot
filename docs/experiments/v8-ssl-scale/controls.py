"""Collect stock controls on layouts reserved exclusively for the playing-strength replication."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from capture import ARENA, HERE

from tools.fast_paired_study import _configure_worker, _single_thread_environment

REPLICATION = range(1013003000, 1013003512)


def stock(job):
    slot, folder = job
    path = folder / f"{slot['board']}.json"
    if path.exists():
        return json.loads(path.read_bytes())
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    with patch.dict(sys.modules, {"candidate": shim}):
        game, _ = ARENA["run_game"](slot, "stock")
    row = {**slot, "final_class": (game["winner"] - slot["seat"]) % 4, "stock_trace": game["trace"]}
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(ARENA["encode"](row))
    tmp.replace(path)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    env = ARENA["corrected_game"]()
    jobs = []
    for i, board in enumerate(REPLICATION):
        seat = i // 2 % 4
        slot = {
            "board": board,
            "seat": seat,
            "field": ARENA["FIELDS"][i % 2],
            "chance": ARENA["_key"](board, 1013003, seat),
            "layout": ARENA["layout"](env.reset(board).board),
        }
        jobs.append((slot, args.folder))
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(stock, jobs))
    assert len({r["layout"] for r in rows}) == len(REPLICATION)
    (HERE / "replication-controls.jsonl.gz").write_bytes(
        gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0)
    )
    print(f"Completed {len(rows)} replication controls", flush=True)


if __name__ == "__main__":
    main()
