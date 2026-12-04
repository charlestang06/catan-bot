"""Force the original turn-40 root on 811220013 and compare the frozen alternatives."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import study
from route_value import OLD, TerminalRoute, history

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment


def fixed(mode):
    base = history.Midgame if mode == "fast" else TerminalRoute

    class OneRoot(base):
        def act(self, view):
            version = view.context.version
            if version < 140 or (version > 140 and self.root is None):
                return PlannerPolicy.act(self, view)
            return super().act(view)

    return OneRoot(True) if mode == "fast" else OneRoot()


def fork(task):
    slot, repeat = task
    suffix = None if repeat < 0 else (140, study.ARENA["_key"](slot["board"], 811263, repeat))
    with patch.object(study, "actor", fixed):
        r = study.play((slot, suffix))
    assert r["fast"]["root"]["version"] == 140
    assert r["terminal"]["opportunities"][0]["version"] == 140
    assert r["terminal"]["root"] is None or r["terminal"]["root"]["version"] == 140
    if repeat < 0:
        whole = json.loads((study.HERE / "archive-case.json").read_bytes())
        assert (
            r["stock"]["trace"] == whole["stock"]["trace"]
            and r["fast"]["trace"] == whole["fast"]["trace"]
        )
    return {
        "repeat": repeat,
        "suffix": suffix[1] if suffix else None,
        "seat": slot["seat"],
        "board": slot["board"],
        "root": r["terminal"]["opportunities"][0],
        "modes": {
            a: {k: v for k, v in r[a].items() if k not in ("opportunities", "root", "stats")}
            for a in study.ARMS
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    args = p.parse_args()
    frozen = json.loads((OLD.parent / "freeze.json").read_bytes())["stages"]["screen"]
    slot = next(r for r in frozen if r["board"] == 811220013)
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(fork, [(slot, j) for j in range(-1, 4)]))
    assert all(row["root"] == rows[0]["root"] for row in rows)
    path = study.HERE / "archive-forks.json"
    if args.mode == "run":
        study.ARENA["dump"](path, rows)
    else:
        assert study.encode(rows) == study.encode(json.loads(path.read_bytes()))
    print([(r["repeat"], [r["modes"][a]["winner"] for a in study.ARMS]) for r in rows])


if __name__ == "__main__":
    main()
