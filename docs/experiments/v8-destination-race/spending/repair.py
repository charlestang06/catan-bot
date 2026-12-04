"""Apply a native legal purchase to the tightened public funding state."""

import argparse
import gzip
import json
import runpy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import player

from colonist_rl.planner.funding import _after_spending
from colonist_rl.planner.race_to_ten import _as_step
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
CORE = runpy.run_path(str(HERE / "study.py"))
ARENA = CORE["arena"]


def project(race, action):
    if action.kind in ("END_TURN", "BUY_DEVELOPMENT_CARD"):
        return _after_spending(race, action)
    if not any(action is a for a in race.view.legal_actions):
        return None
    return race._play(race.initial, race.holder, (_as_step(action),))


class FundedSpending(player.Spending):
    def compare(self, view, stock):
        with patch.object(player, "_after_spending", project):
            return super().compare(view, stock)


def pair(task):
    with patch.dict(CORE["pair"].__globals__, {"Spending": FundedSpending}):
        return CORE["pair"](task)


def identity():
    return {
        "first_actor": CORE["sources"](),
        "repair": {n: ARENA.sha((HERE / n).read_bytes()) for n in ("repair.py", "REPAIR.md")},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "replay", "check"))
    p.add_argument(
        "--stage", choices=("reused", "screen", "confirmation", "futures"), default="screen"
    )
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "repair-freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        schedule = {
            n: ARENA.PANEL["schedule"](d, 64)
            for n, d in (("screen", 811385), ("confirmation", 811386))
        }
        old = json.loads((HERE / "freeze.json").read_bytes())["schedule"]
        assert len({r["layout"] for a in (schedule, old) for v in a.values() for r in v}) == 256
        ARENA.dump(lock, {"sources": identity(), "schedule": schedule})
        return
    manifest = json.loads(lock.read_bytes())
    assert manifest["sources"] == identity()
    if args.stage == "confirmation":
        assert CORE["gate"](
            json.loads((HERE / "repair-screen-summary.json").read_bytes())["groups"]
        )
    if args.stage == "futures":
        roots = [r for r in ARENA.read_rows(HERE / "repair-screen-games.jsonl.gz") if r["root"]][:2]
        tasks = [
            (
                {k: r[k] for k in ARENA.SLOT},
                (r["root"]["version"], ARENA.ARENA["_key"](811387, r["board"], i)),
            )
            for r in roots
            for i in (1, 2, 3)
        ]
    else:
        slots = (
            json.loads((HERE / "freeze.json").read_bytes())["schedule"]["screen"]
            if args.stage == "reused"
            else manifest["schedule"][args.stage]
        )
        tasks = [(j, None) for j in slots]
    path = HERE / f"repair-{args.stage}-games.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(pair, tasks):
                rows.append(r)
                if len(rows) % 8 == 0:
                    print(len(rows), "/", len(tasks), flush=True)
        ARENA.write_rows(path, rows)
    rows = ARENA.read_rows(path)
    for (slot, _), r in zip(tasks, rows, strict=True):
        assert all(r[k] == v for k, v in slot.items()) and bool(r["root"]) == (
            r["candidate"]["trace"] != r["stock"]["trace"]
        )
    if args.stage == "reused":
        old = ARENA.read_rows(HERE / "screen-games.jsonl.gz")
        assert all(r["stock"] == o["stock"] for r, o in zip(rows, old, strict=True))
    report = {"journal_sha256": ARENA.sha(gzip.decompress(path.read_bytes()))}
    if args.stage == "futures":
        assert all(
            r["root"] == next(o["root"] for o in roots if r["board"] == o["board"]) for r in rows
        )
        report["positions"] = [r["board"] for r in roots]
        report["winners"] = [
            [r["board"], task[1][1], r["stock"]["winner"], r["candidate"]["winner"]]
            for r, task in zip(rows, tasks, strict=True)
        ]
    else:
        report["groups"] = CORE["summary"](rows)
        report["advances"] = CORE["gate"](report["groups"])
    dest = HERE / f"repair-{args.stage}-summary.json"
    if args.mode == "run":
        ARENA.dump(dest, report)
    else:
        assert report == json.loads(dest.read_bytes())
    if args.mode == "replay":
        for f in ("peers", "mixed"):
            options = [i for i, r in enumerate(rows) if r["field"] == f]
            if options:
                i = max(options, key=lambda i: (bool(rows[i]["root"]), bool(rows[i]["observed"])))
                assert ARENA.encode(pair(tasks[i])) == ARENA.encode(rows[i])
    print(report.get("groups", {}).get("all", report), flush=True)


if __name__ == "__main__":
    main()
