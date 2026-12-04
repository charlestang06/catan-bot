"""Run the frozen public five-turn search in complete matched games."""

import argparse
import gzip
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from rollout import BUILDER, PublicRoadSearch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "award"))
import run as harness

from tools.fast_paired_study import _configure_worker, _single_thread_environment

base = harness.base


def identity():
    root = HERE.parents[3]
    source = BUILDER.relative_to(root)
    assert BUILDER.read_bytes() == subprocess.check_output(
        ["git", "show", "8e53e2ef:" + str(source)], cwd=root
    )
    return {
        "gameplay_and_old_road": harness.pin(),
        "sampler_commit": "8e53e2ef",
        "sources": {
            str(p.relative_to(root)): base.sha(p.read_bytes())
            for p in (
                BUILDER,
                BUILDER.parent.parent / "largest-army-race/candidate.py",
                root / "tools/public_fact_replay.py",
                root / "tools/joint_strategy_match.py",
                HERE / "rollout.py",
                Path(__file__),
                HERE / "PROTOCOL.md",
            )
        },
    }


def play(task):
    with patch.object(harness, "RetentionPolicy", PublicRoadSearch):
        return harness.play(task)


def report(rows):
    searched = [(row, m) for row in rows for m in row["menus"] if "search" in m]
    evaluated = [(r, m) for r, m in searched if m["search"]["margin"] is not None]
    return {
        "eligible_disagreements": len(searched),
        "full_estimates": len(evaluated),
        "successful_paired_worlds": sum(len(m["search"]["worlds"]) for _, m in searched),
        "unavailable_worlds": sum(len(m["search"]["errors"]) for _, m in searched),
        "root_results": [
            {
                "board": r["board"],
                "stock": m["stock"],
                "site_edge": m["site_edge"],
                "site": m["site_forecast"],
                "margin": m["search"]["margin"],
                "selected": m["selected"],
                "stock_won": r["stock"]["winner"] == r["seat"],
                "search_won": r["roads"]["winner"] == r["seat"],
            }
            for r, m in searched
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("screen", "confirmation", "archive"), default="screen")
    p.add_argument("--workers", type=int, default=2)
    arg = p.parse_args()
    lock = HERE / "freeze.json"
    if arg.mode == "lock":
        assert not lock.exists()
        schedules = {
            n: base.PANEL["schedule"](d, k)
            for n, d, k in (("screen", 811361, 32), ("confirmation", 811362, 64))
        }
        s = [v for stage in schedules.values() for v in stage]
        assert len({r["layout"] for r in s}) == len(s)
        base.dump(lock, {"sources": identity(), "schedule": schedules})
        return
    manifest = json.loads(lock.read_bytes())
    assert manifest["sources"] == identity()
    if arg.stage == "confirmation":
        assert base.gate(base.score(base.read_rows(HERE / "screen-games.jsonl.gz")))
    if arg.stage == "archive":
        known = harness.archives()
        tasks = [
            ({k: r[k] for k in base.SLOT}, r["root"]["version"], None)
            for key in harness.KNOWN
            for r in [known[key]]
        ]
    else:
        tasks = [(r, None, None) for r in manifest["schedule"][arg.stage]]
    path = HERE / f"{arg.stage}-games.jsonl.gz"
    if arg.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(arg.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(play, tasks):
                rows.append(r)
                if arg.stage == "archive" or len(rows) % 4 == 0:
                    print(f"Completed {len(rows)}/{len(tasks)}", flush=True)
        base.write_rows(path, rows)
    rows = base.read_rows(path)
    for r, (slot, version, _) in zip(rows, tasks, strict=True):
        assert all(r[k] == v for k, v in slot.items())
        searched = [m for m in r["menus"] if "search" in m]
        assert len(searched) <= 1
        for m in searched:
            cost = m["search"]
            used = cost["worlds"] + cost["errors"]
            assert len(used) == 4 and len({a["seed"] for a in used}) == 4
            if len(cost["worlds"]) == 4:
                mean = (
                    sum(w["site_edge"]["value"] - w["stock"]["value"] for w in cost["worlds"]) / 4
                )
                assert cost["margin"] == mean and (m["selected"] != m["stock"]) == (mean >= 0.5)
                assert all(
                    all(
                        v["turn"] == m["turn"] + 20 or v["terminal_winner"] is not None
                        for v in (w["site_edge"], w["stock"])
                    )
                    for w in cost["worlds"]
                )
            else:
                assert cost["margin"] is None and m["selected"] == m["stock"]
        if version is not None:
            old = known[r["board"]]
            assert len(searched) == 1 and searched[0]["site_edge"] == old["actual_edge"]
            assert r["stock"] == old["stock"] and r["roads"] == (
                old["roads"] if r["root"] else old["stock"]
            )
    output = {
        "coverage": report(rows),
        "manifest_sha256": base.sha(lock.read_bytes()),
        "journal_sha256": base.sha(gzip.decompress(path.read_bytes())),
    }
    if arg.stage != "archive":
        output["groups"] = base.score(rows)
        output["screen_gate"] = base.gate(output["groups"])
    dest = HERE / f"{arg.stage}-summary.json"
    if arg.mode == "run":
        base.dump(dest, output)
    else:
        assert json.loads(dest.read_bytes()) == output
    if arg.mode == "replay" and rows:
        i = next(
            (i for i, r in enumerate(rows) if r["root"]),
            next((i for i, r in enumerate(rows) if any("search" in m for m in r["menus"])), 0),
        )
        assert base.encode(play(tasks[i])) == base.encode(rows[i])
    print(output["coverage"], flush=True)


if __name__ == "__main__":
    main()
