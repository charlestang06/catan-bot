"""Run the frozen road continuation player in the matched v8 arena."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from policy import PREVIOUS, RetentionPolicy

from tools.fast_paired_study import _configure_worker, _single_thread_environment

base = import_module("study")
HERE = Path(__file__).resolve().parent
KNOWN = (811260029, 811300029, 811300047, 811303062)


def archives():
    data = [json.loads((PREVIOUS / "funding-known-case.json").read_bytes())]
    for stage in ("shared", "independent"):
        data.extend(base.read_rows(PREVIOUS / f"funding-{stage}-games.jsonl.gz"))
    return {r["board"]: r for r in data if r["board"] in KNOWN}


def pin():
    inherited = json.loads((PREVIOUS / "funding-freeze.json").read_bytes())["implementation"]
    assert base.pin() == inherited["baseline"]
    for fname, digest in inherited["new_files"].items():
        assert digest == base.sha((PREVIOUS / fname).read_bytes())
    return {
        "stock_gameplay": inherited["baseline"]["game_sources"],
        "previous_funding_sha256": base.sha((PREVIOUS / "funding-freeze.json").read_bytes()),
        "sources": {
            f: base.sha((HERE / f).read_bytes()) for f in ("run.py", "policy.py", "PROTOCOL.md")
        },
    }


def play(task):
    slot, version, seed = task

    class Observer(RetentionPolicy):
        def act(self, view):
            if version is None or view.context.version == version:
                return super().act(view)
            from colonist_rl.planner import PlannerPolicy

            return PlannerPolicy.act(self, view)

    with patch.object(base, "AwardRoadPolicy", Observer):
        row = base.compare((slot, (version, seed) if seed is not None else None, None))
    if version is not None:
        assert len(row["menus"]) == 1 and row["menus"][0]["version"] == version
    return row


def execute(tasks, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        rows = []
        for row in pool.map(play, tasks):
            rows.append(row)
            if len(rows) % 8 == 0:
                print(f"Played {len(rows)}/{len(tasks)}", flush=True)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument(
        "--stage", choices=("screen", "confirmation", "archive", "futures"), default="screen"
    )
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        stages = {
            k: base.PANEL["schedule"](domain, n)
            for k, domain, n in (("screen", 811350, 48), ("confirmation", 811351, 64))
        }
        prior = {r["layout"] for r in archives().values()}
        all_slots = [s for rows in stages.values() for s in rows]
        assert len({s["layout"] for s in all_slots} - prior) == len(all_slots)
        base.dump(lock, {"pin": pin(), "schedule": stages})
        return
    manifest = json.loads(lock.read_bytes())
    assert pin() == manifest["pin"]
    stage = args.stage
    if stage == "confirmation":
        assert base.gate(base.score(base.read_rows(HERE / "screen-games.jsonl.gz")))
    if stage in ("screen", "confirmation"):
        tasks = [(s, None, None) for s in manifest["schedule"][stage]]
    else:
        chosen = archives()
        assert set(chosen) == set(KNOWN)
        if stage == "futures":
            changed = {
                r["board"] for r in base.read_rows(HERE / "archive-games.jsonl.gz") if r["root"]
            }
        else:
            changed = set(KNOWN)
        tasks = [
            ({k: r[k] for k in base.SLOT}, r["root"]["version"], seed)
            for key in KNOWN
            if key in changed
            for r in [chosen[key]]
            for seed in (
                [None]
                if stage == "archive"
                else [base.ARENA["_key"](key, 811352, j) for j in range(2)]
            )
        ]
    journal = HERE / f"{stage}-games.jsonl.gz"
    if args.mode == "run":
        rows = execute(tasks, args.workers)
        base.write_rows(journal, rows)
    rows = base.read_rows(journal)
    for row, (slot, version, _) in zip(rows, tasks, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        if stage == "archive":
            assert row["stock"] == chosen[slot["board"]]["stock"]
    result = {
        "boards": len({r["board"] for r in rows}),
        "traces": len(rows),
        "journal_sha256": base.sha(gzip.decompress(journal.read_bytes())),
        "manifest_sha256": base.sha(lock.read_bytes()),
    }
    if stage in ("screen", "confirmation"):
        result["groups"] = base.score(rows)
        result["screen_gate"] = base.gate(result["groups"])
    else:
        result["cases"] = [
            {
                "board": r["board"],
                "future_seed": t[2],
                "stock_road": r["menus"][0]["stock"],
                "chosen_road": r["menus"][0]["selected"],
                "stock": r["stock"],
                "candidate": r["roads"],
            }
            for r, t in zip(rows, tasks, strict=True)
        ]
    path = HERE / f"{stage}-summary.json"
    if args.mode == "run":
        base.dump(path, result)
    else:
        assert result == json.loads(path.read_bytes())
    if args.mode == "replay" and rows:
        index = next((i for i, r in enumerate(rows) if r["root"]), 0)
        assert base.encode(play(tasks[index])) == base.encode(rows[index])
    print(result.get("groups", {}).get("all", {"cases": len(rows)}), flush=True)


if __name__ == "__main__":
    main()
