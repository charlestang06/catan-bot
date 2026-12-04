"""Replication of the unmodified historical fastest route followed for three own turns."""

import argparse
import gzip
import json
import math
import runpy
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

import numpy as np
import study
from route_value import OLD, history

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE, ARENA = study.HERE, study.ARENA
PIN = HERE / "fast-replication-freeze.json"
JOURNAL = HERE / "fast-replication-games.jsonl.gz"
SUMMARY = HERE / "fast-replication-summary.json"


def play(slot):
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: history.Midgame(True)
    with patch.dict(sys.modules, {"candidate": shim}):
        alt, changed = ARENA["run_game"](slot, "challenger")
        root = alt["decisions"][0] if alt["decisions"] else None
        if root or slot["board"] % 1000 < 2:
            stock, base = ARENA["run_game"](slot, "stock")
            assert stock["deck"] == alt["deck"] and all(
                a == b for a, b in zip(stock["rolls"], alt["rolls"])
            )
            if root:
                diff = next((x, y) for x, y in zip(base, changed) if x != y)
                for e, key in zip(diff, ("stock", "selected"), strict=True):
                    assert e[:4] == [root["version"], root["turn"], slot["seat"], "act"]
                    assert [e[4]["kind"], e[4]["target"]] == list(root[key])
            else:
                assert all(stock[k] == alt[k] for k in stock)
        else:
            stock = alt
    compact = lambda r: {k: r[k] for k in ("winner", "turn", "points", "trace")}
    return {
        **slot,
        "stock": compact(stock),
        "fast": compact(alt),
        "root": root,
        "stats": alt["stats"],
    }


def identity():
    return {
        "protocol": study.sha((HERE / "FAST-REPLICATION.md").read_bytes()),
        "runner": study.sha((HERE / "fast_replication.py").read_bytes()),
        "historical_policy": study.sha(OLD.read_bytes()),
        "base_sources": study.freeze(),
    }


def lock():
    slots = study.lib["schedule"](811262, 96)
    root = study.EXPERIMENTS.parents[1]
    layout_module = runpy.run_path(str(OLD.parents[1] / "layouts.py"))
    hashes = layout_module["hashes"]
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", "1b6089fc", "docs/experiments"], cwd=root, text=True
    ).splitlines()
    known = set()
    for p in names:
        if p.endswith(("freeze.json", "/boards.json")):
            known.update(
                hashes(
                    json.loads(subprocess.check_output(["git", "show", "1b6089fc:" + p], cwd=root))
                )
            )
    for p in HERE.parent.glob("*/freeze.json"):
        known.update(hashes(json.loads(p.read_bytes())))
    layouts = {s["layout"] for s in slots}
    assert len(layouts) == 96 and not layouts & known
    suffix_keys = {
        ARENA["_key"](r["board"], 811262, j)
        for r in study.read("screen")
        if r["terminal"]["root"]
        for j in range(2)
    }
    assert not suffix_keys & {r["chance"] for r in slots}
    return {
        "identity": identity(),
        "historical_and_current_registered_layouts_checked": len(known),
        "schedule": slots,
    }


def score(rows):
    out = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        diffs = []
        strata = {}
        for r in group:
            delta = int(r["fast"]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            diffs.append(delta)
            strata.setdefault((r["seat"], r["field"]), []).append(delta)
            assert bool(r["root"]) == (r["fast"]["trace"] != r["stock"]["trace"])
        rng = np.random.default_rng(811262)
        boot = sum(rng.choice(d, (20000, len(d))).sum(axis=1) for d in strata.values()) / len(group)
        gains, losses = diffs.count(1), diffs.count(-1)
        flips = gains + losses
        out[field] = {
            "boards": len(group),
            "stock": sum(r["stock"]["winner"] == r["seat"] for r in group),
            "fast": sum(r["fast"]["winner"] == r["seat"] for r in group),
            "gained": gains,
            "lost": losses,
            "delta_pp": 100 * sum(diffs) / len(group),
            "paired_ci95_pp": (np.quantile(boot, [0.025, 0.975]) * 100).tolist(),
            "changed": sum(bool(r["root"]) for r in group),
            "routes": dict(Counter(r["root"]["route"] for r in group if r["root"])),
            "paired_one_sided_p": sum(math.comb(flips, k) for k in range(gains, flips + 1))
            / 2**flips,
        }
    return {
        "groups": out,
        "passed": bool(
            out["all"]["delta_pp"] >= 2
            and out["all"]["paired_ci95_pp"][0] > 0
            and all(out[f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
        ),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("lock", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    if a.phase == "lock":
        assert not PIN.exists()
        ARENA["dump"](PIN, lock())
        return
    pin = json.loads(PIN.read_bytes())
    assert pin["identity"] == identity()
    slots = pin["schedule"]
    if a.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(play, slots):
                rows.append(r)
                if len(rows) % 16 == 0:
                    print("Replicated", len(rows), "/ 96", flush=True)
        raw = b"".join(study.encode(r) + b"\n" for r in rows)
        JOURNAL.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(JOURNAL.read_bytes())
    rows = [json.loads(s) for s in raw.splitlines()]
    assert all(all(r[k] == v for k, v in s.items()) for s, r in zip(slots, rows, strict=True))
    result = {
        **score(rows),
        "freeze_sha256": study.sha(PIN.read_bytes()),
        "journal_sha256": study.sha(raw),
    }
    if a.phase == "run":
        ARENA["dump"](SUMMARY, result)
    else:
        assert json.loads(SUMMARY.read_bytes()) == result
    if a.phase == "replay":
        for field in ("peers", "mixed"):
            target = next(
                (r for r in rows if r["field"] == field and r["root"]),
                next(r for r in rows if r["field"] == field),
            )
            slot = next(s for s in slots if s["board"] == target["board"])
            assert study.encode(play(slot)) == study.encode(target)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
