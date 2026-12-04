"""Run the preregistered two-point route experiments."""

import argparse
import gzip
import hashlib
import json
import runpy
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np
from candidate import Midgame

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ARENA = runpy.run_path(str(HERE.parents[1] / "v8-expansion-choice/arena.py"))
encode, sha = ARENA["encode"], ARENA["sha"]
ARMS = ("single", "follow")


schedule = runpy.run_path(str(HERE.parent / "panel.py"))["schedule"]


def one(slot, mode):
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: Midgame(mode == "follow")
    with patch.dict(sys.modules, {"candidate": shim}):
        return ARENA["run_game"](slot, "stock" if mode == "stock" else "challenger")


def compare(stock, candidate):
    assert stock["deck"] == candidate["deck"]
    assert all(a == b for a, b in zip(stock["rolls"], candidate["rolls"]))


def compact(raw):
    return {k: raw[k] for k in ("winner", "points", "turn", "trace")}


def expect_prefix(a, b, root):
    diffs = next(((x, y) for x, y in zip(a, b) if x != y), None)
    assert diffs
    for x, key in zip(diffs, ("stock", "selected"), strict=True):
        assert x[:2] == [root["version"], root["turn"]] and x[3] == "act"
        assert [x[4]["kind"], x[4]["target"]] == list(root[key])


def play(task):
    slot, arms = task
    base, original = one(slot, "stock")
    row = {**slot, "stock": compact(base)}
    prior = None
    for arm in arms:
        # After the one-action pass, the two policies are equal everywhere if no root was selected.
        if prior is not None and not prior["decisions"]:
            out, events = prior, original
        else:
            out, events = one(slot, arm)
        compare(base, out)
        if out["decisions"]:
            root = out["decisions"][0]
            expect_prefix(original, events, root)
            if prior is not None:
                assert encode(root) == encode(prior["decisions"][0])
                if not (out["stats"].get("follow_override") or out["stats"].get("saved")):
                    assert out["trace"] == prior["trace"]
        else:
            assert out["trace"] == base["trace"]
        row[arm] = {
            **compact(out),
            "root": out["decisions"][0] if out["decisions"] else None,
            "stats": out["stats"],
        }
        prior = out
    return row


def summary(rows, arms):
    result = {}
    for arm in arms:
        reports = {}
        for field in ("all", "peers", "mixed"):
            subset = [r for r in rows if field in ("all", r["field"])]
            diff = lambda r, arm=arm: (
                int(r[arm]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            )
            rng = np.random.default_rng(811220)
            sample = np.zeros(10000)
            for group in sorted({(r["field"], r["seat"]) for r in subset}):
                d = [diff(r) for r in subset if (r["field"], r["seat"]) == group]
                sample += rng.choice(d, (len(sample), len(d))).sum(axis=1)
            roots = [r[arm]["root"] for r in subset if r[arm]["root"]]
            cnt = Counter()
            for r in subset:
                cnt.update(r[arm]["stats"])
            reports[field] = {
                "boards": len(subset),
                "stock_wins": sum(r["stock"]["winner"] == r["seat"] for r in subset),
                "wins": sum(r[arm]["winner"] == r["seat"] for r in subset),
                "gained": sum(diff(r) == 1 for r in subset),
                "lost": sum(diff(r) == -1 for r in subset),
                "eligible_boards": sum(r[arm]["stats"].get("opportunities", 0) > 0 for r in subset),
                "changed": len(roots),
                "delta_pp": 100 * sum(diff(r) for r in subset) / len(subset),
                "ci95_pp": (100 * np.quantile(sample, [0.025, 0.975]) / len(subset)).tolist(),
                "by_initial_score": Counter(x["own"] for x in roots),
                "selected_routes": Counter(x["route"] for x in roots),
                "stock_routes": Counter(x["stock_route"] for x in roots),
                "stats": cnt,
            }
        result[arm] = reports
    return result


def gate(groups):
    eligible = []
    for arm in ARMS:
        r = groups[arm]
        if (
            r["all"]["changed"] >= 8
            and r["all"]["gained"] - r["all"]["lost"] >= 3
            and all(r[f]["wins"] >= r[f]["stock_wins"] for f in ("peers", "mixed"))
        ):
            eligible.append(arm)
    return max(eligible, key=lambda a: (groups[a]["all"]["wins"], a == "single"), default=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "run", "check", "replay"))
    parser.add_argument("--stage", choices=("screen", "holdout"), default="screen")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    freeze = HERE / "freeze.json"
    identity = {
        p: sha((HERE / p).read_bytes()) for p in ("candidate.py", "study.py", "PROTOCOL.md")
    }
    identity["panel"] = sha((HERE.parent / "panel.py").read_bytes())
    identity["arena"] = sha((HERE.parents[1] / "v8-expansion-choice/arena.py").read_bytes())
    identity["game_sources"] = ARENA["_source_digest"]()
    if args.phase == "lock":
        assert not freeze.exists()
        stages = {"screen": schedule(811220, 96), "holdout": schedule(811221, 128)}
        layouts = [r["layout"] for stage in stages.values() for r in stage]
        assert len(set(layouts)) == 224
        ARENA["dump"](freeze, {"identity": identity, "stages": stages})
        return
    spec = json.loads(freeze.read_bytes())
    assert identity == spec["identity"]
    slots = spec["stages"][args.stage]
    arms = ARMS
    if args.stage == "holdout":
        selected = gate(json.loads((HERE / "screen-summary.json").read_bytes())["arms"])
        assert selected, "No arm passed the frozen screen"
        arms = (selected,)
    journal = HERE / (args.stage + "-games.jsonl.gz")
    result = HERE / (args.stage + "-summary.json")
    if args.phase == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(play, [(s, arms) for s in slots]):
                rows.append(row)
                if len(rows) % 8 == 0:
                    print("Completed", len(rows), "/", len(slots), flush=True)
        raw = b"".join(encode(r) + b"\n" for r in rows)
        journal.write_bytes(gzip.compress(raw, mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    assert all(all(r[k] == v for k, v in s.items()) for r, s in zip(rows, slots, strict=True))
    groups = summary(rows, arms)
    values = {"journal_sha256": hashlib.sha256(raw).hexdigest(), "arms": groups}
    if args.stage == "screen":
        values["advanced"] = gate(groups)
    if args.phase == "run":
        ARENA["dump"](result, values)
    else:
        assert json.loads(encode(values)) == json.loads(result.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        for field in ("peers", "mixed"):
            r = next((q for q in rows if q["field"] == field and q[arms[0]]["root"]), None)
            if r:
                s = next(s for s in slots if s["board"] == r["board"])
                assert encode(play((s, arms))) == encode(r)
    print(json.dumps(values))


if __name__ == "__main__":
    main()
