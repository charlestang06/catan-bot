"""Check how the actual closing seat financed its settlement on the new validation boards."""

import argparse
import json
import runpy
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "forecast"))
from capture import _configure_worker, _single_thread_environment
from evaluate import ARENA, HERE, pivot, records

audit = runpy.run_path(str(HERE.parent / "financing/study.py"))


def play(task):
    return audit["play"](task)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    public = records(HERE / "fresh.jsonl.gz")
    pred = records(HERE / "fresh-predictions.jsonl.gz")
    weight = json.loads((HERE / "freeze.json").read_bytes())["fit"]["weight"]
    index = {(r["board"], r["site"]): r for r in pred if r["rival8"]}
    tasks = []
    for g in public:
        grouped = defaultdict(list)
        for q in g["projects"]:
            if (g["board"], q["site"]) in index:
                grouped[q["first"]["version"]].append(q)
        if grouped:
            tasks.append((g, dict(grouped)))
    file = HERE / "market-receipts.json"
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            raw = [x for b in pool.map(play, tasks) for x in b]
        for item in raw:
            for project in item["projects"]:
                r = index[item["board"], project["site"]]
                old = float(pivot([r], "original", 8)[0])
                new = float(pivot([r], "trade", 8)[0])
                project["original_rival8"] = old
                project["trade_rival8"] = old + weight * (new - old)
        file.write_text(json.dumps(raw, indent=2) + "\n")
    rows = json.loads(file.read_bytes())
    counts = Counter()
    project_counts = Counter()
    changes = defaultdict(list)
    for r in rows:
        for pr in r["projects"]:
            assert pr["first"] == index[r["board"], pr["site"]]["first"]
        for flag, enabled in r["funding"].items():
            if enabled:
                counts[flag] += 1
                project_counts[flag] += len(r["projects"])
        key = "domestic" if r["funding"]["completed_domestic"] else "other"
        changes[key].extend(pr["trade_rival8"] - pr["original_rival8"] for pr in r["projects"])
    assert sum(len(r["projects"]) for r in rows) == len(index)
    summary = {
        "boards": len(tasks),
        "projects": len(index),
        "distinct_closing_purchases": len(rows),
        "purchase_exposures": dict(counts),
        "project_exposures": dict(project_counts),
        "mean_risk_change": {k: sum(ds) / len(ds) for k, ds in changes.items()},
        "zero_cases": [r for r in rows if any(pr["trade_rival8"] == 0 for pr in r["projects"])],
    }
    out = HERE / "market-summary.json"
    if a.mode == "run":
        out.write_text(json.dumps(summary, indent=2) + "\n")
    assert ARENA["encode"](summary) == ARENA["encode"](json.loads(out.read_bytes()))
    print(len(rows), counts, project_counts, summary["mean_risk_change"], flush=True)


if __name__ == "__main__":
    main()
