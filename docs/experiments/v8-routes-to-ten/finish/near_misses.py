"""Replay all unused archived stock losses ending on nine points with the frozen arms."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor

from study import ARCHIVE, ARENA, HERE, SLOT, compare, source_pin, summarize

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("op", choices=["run", "check", "replay"])
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    assert source_pin() == json.loads((HERE / "freeze.json").read_bytes())["sources"]
    originals = [
        r
        for i, r in enumerate(ARCHIVE())
        if not (64 <= i < 160 or 192 <= i < 288)
        and r["stock"]["winner"] != r["seat"]
        and r["stock"]["points"][r["seat"]] == 9
    ]
    tasks = [({k: r[k] for k in SLOT}, r["stock"]) for r in originals]
    path = HERE / "near-miss-boards.jsonl.gz"
    if args.op == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(compare, tasks), 1):
                rows.append(row)
                if i % 8 == 0:
                    print("near miss", i, len(tasks), flush=True)
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(path.read_bytes())
    rows = [json.loads(s) for s in raw.splitlines()]
    for row, (slot, stock) in zip(rows, tasks, strict=True):
        assert {k: row[k] for k in SLOT} == slot and row["stock"]["trace"] == stock["trace"]
        if args.op == "replay" and row["extended"]["root"]:
            assert ARENA["encode"](compare((slot, stock))) == ARENA["encode"](row)
    outcome = {"journal_sha256": ARENA["sha"](raw), "groups": summarize(rows)}
    output = HERE / "near-miss-summary.json"
    if args.op == "run":
        ARENA["dump"](output, outcome)
    else:
        assert json.loads(output.read_bytes()) == outcome
    print(outcome["groups"]["all"])


if __name__ == "__main__":
    main()
