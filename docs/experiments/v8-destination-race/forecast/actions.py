"""Independently rerun native games and retain stock root moves and settlement events."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

from capture import (
    ARENA,
    HERE,
    STAGES,
    PlannerPolicy,
    _configure_worker,
    _single_thread_environment,
)


def play(slot):
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = PlannerPolicy
    with patch.dict(sys.modules, {"candidate": shim}):
        raw, events = ARENA["run_game"](slot, "stock")
    return {
        "board": slot["board"],
        "trace": raw["trace"],
        "turn": raw["turn"],
        "winner": raw["winner"],
        "focal_actions": [
            [v, k["kind"], k["target"]]
            for v, _, a, t, k in events
            if t == "act" and a == slot["seat"]
        ],
        "settlements": [
            [v, t, a, k["target"]]
            for v, t, a, act, k in events
            if act == "act" and k["kind"] == "BUILD_SETTLEMENT"
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--stage", choices=STAGES, default="development")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    slots = json.loads((HERE / "assignments.json").read_bytes())["schedules"][args.stage]
    path = HERE / (args.stage + "-actions.jsonl.gz")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            lines = [ARENA["encode"](r) + b"\n" for r in pool.map(play, slots)]
        path.write_bytes(gzip.compress(b"".join(lines), mtime=0))
    rows = [json.loads(b) for b in gzip.decompress(path.read_bytes()).splitlines()]
    for r, s in zip(rows, slots, strict=True):
        assert r["board"] == s["board"] and r["winner"] in range(4) and len(r["trace"]) == 64
    print(args.stage, len(rows), flush=True)


if __name__ == "__main__":
    main()
