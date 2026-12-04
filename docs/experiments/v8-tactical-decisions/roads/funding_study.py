"""Independent whole-game and exact-state comparison for completed funding plans."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import study
from completed_funding import CompletedFunding

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = study.HERE


def play(task):
    with patch.object(study, "AwardRoadPolicy", CompletedFunding):
        return study.compare(task)


def frozen():
    return {
        "baseline": study.pin(),
        "new_files": {
            n: study.sha((HERE / n).read_bytes())
            for n in ("completed_funding.py", "funding_study.py", "COMPLETED-FUNDING.md")
        },
        "primary_manifest": study.sha((HERE / "freeze.json").read_bytes()),
    }


def execute(tasks, n):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(n, initializer=_configure_worker) as pool,
    ):
        rows = []
        for r in pool.map(play, tasks):
            rows.append(r)
            if len(rows) % 8 == 0:
                print("Completed", len(rows), "/", len(tasks), flush=True)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("lock", "run", "case", "forks", "check", "replay"))
    parser.add_argument(
        "--stage", choices=("independent", "shared", "confirmation"), default="independent"
    )
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    path = HERE / "funding-freeze.json"
    if args.mode == "lock":
        assert not path.exists()
        orig = json.loads((HERE / "freeze.json").read_bytes())["schedule"]
        schedules = {
            "independent": study.PANEL["schedule"](811303, 64),
            "confirmation": study.PANEL["schedule"](811304, 96),
            "shared": orig["screen"],
        }
        assert (
            len(
                {
                    r["layout"]
                    for group in (*schedules.values(), orig["confirmation"])
                    for r in group
                }
            )
            == 352
        )
        study.dump(path, {"implementation": frozen(), "schedule": schedules})
        return
    pin = json.loads(path.read_bytes())
    assert pin["implementation"] == frozen()
    if args.mode == "case":
        previous = json.loads((HERE / "known-case.json").read_bytes())
        slot = {k: previous["one_edge"][k] for k in study.SLOT}
        r = play((slot, None, None))
        assert r["stock"] == previous["natural"]["stock"]
        if r["root"] and r["actual_edge"] == 30:
            assert r["roads"] == previous["one_edge"]["roads"]
        study.dump(HERE / "funding-known-case.json", r)
        print(r["menus"])
        return
    if args.stage == "confirmation":
        assert study.gate(study.score(study.read_rows(HERE / "funding-independent-games.jsonl.gz")))
    slots = pin["schedule"][args.stage]
    journal = HERE / ("funding-" + args.stage + "-games.jsonl.gz")
    summary = HERE / ("funding-" + args.stage + "-summary.json")
    if args.mode == "run":
        if args.stage == "shared":
            originals = study.read_rows(HERE / "screen-games.jsonl.gz")
            assert all(
                all(r[k] == s[k] for k in study.SLOT) for r, s in zip(originals, slots, strict=True)
            )
            # The revised policy changes only the price at a stock equal-award menu.
            # A complete stock trace with no such menu is also the complete revised trace.
            jobs = [(s, None, None) for s, r in zip(slots, originals, strict=True) if r["menus"]]
            played = {r["board"]: r for r in execute(jobs, args.workers)}
            unchanged = [r for r in originals if not r["menus"]]
            assert all(r["stock"] == r["roads"] and r["root"] is None for r in unchanged)
            played.update({r["board"]: r for r in unchanged})
            observed = [played[s["board"]] for s in slots]
        else:
            observed = execute([(s, None, None) for s in slots], args.workers)
        study.write_rows(journal, observed)
    rows = study.read_rows(journal)
    assert all(all(r[k] == s[k] for k in study.SLOT) for r, s in zip(rows, slots, strict=True))
    groups = study.score(rows)
    report = {
        "groups": groups,
        "advances": study.gate(groups),
        "journal_sha256": study.sha(gzip.decompress(journal.read_bytes())),
        "manifest_sha256": study.sha(path.read_bytes()),
    }
    if args.mode == "run":
        study.dump(summary, report)
    else:
        assert json.loads(summary.read_bytes()) == report
    if args.stage == "shared" and (HERE / "screen-games.jsonl.gz").exists():
        base = study.read_rows(HERE / "screen-games.jsonl.gz")
        assert all(r["stock"] == s["stock"] for r, s in zip(rows, base, strict=True))
    if args.mode == "forks":
        assert args.stage == "independent"
        sources = [r for r in rows if r["root"]][:4]
        sources = {r["board"]: r for r in sources}
        jobs = []
        for r in sources.values():
            slot = {k: r[k] for k in study.SLOT}
            for j in range(4):
                seed = study.ARENA["_key"](r["board"], 811305, j)
                jobs.append((slot, (r["root"]["version"], seed), None))
        forked = execute(jobs, args.workers)
        for r, task in zip(forked, jobs, strict=True):
            r["suffix_chance"] = task[1][1]
            assert r["root"] == sources[r["board"]]["root"]
        study.write_rows(HERE / "funding-forks.jsonl.gz", forked)
    if args.mode == "replay":
        for f in ("peers", "mixed"):
            row = next(
                (r for r in rows if r["field"] == f and r["root"]),
                next(r for r in rows if r["field"] == f),
            )
            assert study.encode(
                play(({k: row[k] for k in study.SLOT}, None, None))
            ) == study.encode(row)
    print(groups["all"], flush=True)


if __name__ == "__main__":
    main()
