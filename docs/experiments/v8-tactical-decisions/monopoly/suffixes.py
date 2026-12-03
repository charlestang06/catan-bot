"""Compare the same changed declarations under three new paired continuations."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from study import ARENA, HERE, SLOT, pair, records

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def measurable(root):
    return {
        k: v
        for k, v in root.items()
        if k not in ("actual_haul_if_observed", "native_continuations")
    }


def compare(task):
    slot, original, repeat = task
    seed = ARENA["_key"](811312, slot["board"], repeat)
    version = original["version"]
    run = ARENA["run_game"]
    tape = run.__globals__["ChanceTape"]

    class PairedSuffix(tape):
        def step(self, driver, view, action):
            if view.context.version >= version:
                self.seed = seed
            return super().step(driver, view, action)

    with patch.dict(run.__globals__, {"ChanceTape": PairedSuffix}):
        data = pair((slot, None))
    assert ARENA["encode"](measurable(data["root"])) == ARENA["encode"](measurable(original))
    return {
        "board": slot["board"],
        "seat": slot["seat"],
        "field": slot["field"],
        "suffix": seed,
        "version": version,
        "repeat": repeat,
        "stock": data["stock"],
        "payout": data["payout"],
        "root_haul": data["root"]["actual_haul_if_observed"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["lock", "run", "check", "replay"])
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    pin = {
        str(f.name): ARENA["sha"](f.read_bytes())
        for f in (HERE / "freeze.json", HERE / "SUFFIXES.md", HERE / "suffixes.py")
    }
    prereg = HERE / "suffix-freeze.json"
    if args.mode == "lock":
        assert not prereg.exists() and not (HERE / "archive-games.jsonl.gz").exists()
        ARENA["dump"](prereg, pin)
        return
    assert pin == json.loads(prereg.read_bytes())
    selected = [r for r in records(HERE / "archive-games.jsonl.gz") if r["root"]][:3]
    tasks = [({k: r[k] for k in SLOT}, r["root"], j) for r in selected for j in range(3)]
    path = HERE / "suffixes.json"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            futures = list(pool.map(compare, tasks))
    else:
        futures = json.loads(path.read_bytes())["futures"]
    assert len(futures) == len(tasks)
    for r, (s, root, j) in zip(futures, tasks, strict=True):
        assert r["board"] == s["board"] and r["repeat"] == j and r["version"] == root["version"]
    result = {
        "separate_roots": len(selected),
        "paired_futures": len(futures),
        "wins": {k: sum(r[k]["winner"] == r["seat"] for r in futures) for k in ("stock", "payout")},
        "gained": sum(r["payout"]["winner"] == r["seat"] != r["stock"]["winner"] for r in futures),
        "lost": sum(r["stock"]["winner"] == r["seat"] != r["payout"]["winner"] for r in futures),
        "futures": futures,
    }
    if args.mode == "run":
        ARENA["dump"](path, result)
    else:
        assert result == json.loads(path.read_bytes())
        if tasks and args.mode == "replay":
            assert compare(tasks[0]) == futures[0]
    print({k: v for k, v in result.items() if k != "futures"})


if __name__ == "__main__":
    main()
