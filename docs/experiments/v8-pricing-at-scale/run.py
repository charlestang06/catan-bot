"""Freeze, run or rescore a matched comparison of v8 offer pricing."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import platform
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "174dcc2af5d642fbbc61398f3ae5133d83305c3f"
PRIOR_BOOK = "a0d4876a"
DOMAIN = 986754
COUNT = 256
SCORE_SEED = 986754733
SOURCE = HERE.parent / "v7-improvements" / "pricing" / "panel.py"
spec = importlib.util.spec_from_file_location("v8_price_games", SOURCE)
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)
harness.DOMAIN = DOMAIN
FIELDS = ("peer", "mixed")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_output(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2) + "\n")


def layout(seed):
    board = corrected_game().reset(seed).board
    tiles = sorted((t.q, t.r, t.resource, t.number) for t in board.tiles)
    ports = sorted(
        (sorted(board.vertices[v] for v in p.vertices), p.resource or "ANY", p.ratio)
        for p in board.ports
    )
    return sha(encode([tiles, ports]))


def play_pair(index):
    return harness.pair(index)


def runtime():
    corrected_game().reset(DOMAIN * 1000)
    assert PlannerPolicy().identity == "public-planner-v8"
    assert PlannerPolicy()._bank_settlement is None
    assert PlannerPolicy(road_building_finish=False).identity == "public-planner-v7"
    # Only gameplay source belongs in reproducibility checks. Record every imported
    # package/tool file, including helpers indirectly loaded by the original harness.
    project_files = {Path(__file__).resolve(), HERE / "PROTOCOL.md", SOURCE}
    for module in tuple(sys.modules.values()):
        name = getattr(module, "__file__", None)
        if not name:
            continue
        path = Path(name).resolve()
        if path.suffix == ".py" and any(path.is_relative_to(ROOT / d) for d in ("src", "tools")):
            project_files.add(path)
    return {
        "engine": verify_engine_installation(),
        "source": {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in sorted(project_files)},
        "python": platform.python_version(),
        "numpy": np.__version__,
        "base": BASE,
    }


def make_lock():
    prior = {}
    for panel in ("games", "adoption"):
        filename = f"docs/experiments/v7-trade-promotion/{panel}/boards.json"
        raw = subprocess.check_output(["git", "show", f"{PRIOR_BOOK}:{filename}"], cwd=ROOT)
        data = json.loads(raw)["boards"]
        entries = data.values() if isinstance(data, dict) else data
        prior[panel] = {r["layout"] for r in entries}
    prior["v8_pricing_compatibility"] = {layout(982617000 + idx) for idx in range(32)}
    old = set().union(*prior.values())
    schedule = []
    layouts = set()
    for i in range(COUNT):
        seed = DOMAIN * 1000 + i
        key = layout(seed)
        assert key not in old and key not in layouts
        layouts.add(key)
        schedule.append(dict(board=seed, field=FIELDS[i % 2], seat=i // 2 % 4, layout=key))
    return {
        **runtime(), "prior_layouts": {name: len(keys) for name, keys in prior.items()},
        "prior_unique": len(old), "chance_domain": DOMAIN, "bootstrap_seed": SCORE_SEED,
        "schedule": schedule,
    }


def score(rows):
    result = {}
    for field in ("all", *FIELDS):
        sample = [r for r in rows if field in ("all", r["field"])]
        totals = {
            arm: {
                "wins": sum(r[arm]["winner"] == r["seat"] for r in sample),
                "sent": sum(r[arm]["sent"] for r in sample),
                "accepted": sum(r[arm]["accepted"] for r in sample),
                "fallback_sent": sum(r[arm].get("fallback_sent", 0) for r in sample),
                "fallback_accepted": sum(r[arm]["fallback_accepted"] for r in sample),
            } for arm in ("protected", "learned")
        }
        strata = {}
        for r in sample:
            delta = int(r["learned"]["winner"] == r["seat"]) - int(r["protected"]["winner"] == r["seat"])
            strata.setdefault((r["field"], r["seat"]), []).append(delta)
        rng = np.random.default_rng(SCORE_SEED)
        estimates = np.zeros(20000)
        for key in sorted(strata):
            group = np.asarray(strata[key])
            estimates += rng.choice(group, (20000, len(group))).sum(axis=1)
        diffs = np.concatenate(list(strata.values()))
        result[field] = {
            "boards": len(sample), **totals, "gained": int((diffs == 1).sum()),
            "lost": int((diffs == -1).sum()), "delta_pp": 100 * float(diffs.mean()),
            "ci95_pp": (100 * np.quantile(estimates / len(sample), [.025, .975])).tolist(),
            "changed_traces": sum(r["protected"]["trace"] != r["learned"]["trace"] for r in sample),
        }
    return result


def check(row, expected):
    assert all(row[key] == expected[key] for key in ("board", "field", "seat"))
    a, b = row["protected"], row["learned"]
    assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
    for g in (a, b):
        assert g["winner"] in range(4) and len(g["points"]) == 4 and g["points"][g["winner"]] >= 10
        assert g["fallback_accepted"] <= g["accepted"] <= g["sent"] <= g["windows"]
        assert len(g["trace"]) == 64 and g["rolls"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "play", "score", "replay"))
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=5)
    parser.add_argument("--cache", type=Path, default=ROOT / "runs" / "v8-pricing-at-scale")
    args = parser.parse_args()
    lock_file = HERE / "freeze.json"
    if args.phase == "freeze":
        assert not lock_file.exists()
        json_output("freeze.json", make_lock())
        print("Locked", COUNT, "pairs", sha(lock_file.read_bytes()), flush=True)
        return
    lock = json.loads(lock_file.read_bytes())
    identity = sha(lock_file.read_bytes())
    schedule = lock["schedule"]
    assert len(schedule) == COUNT and len({r["board"] for r in schedule}) == COUNT
    if args.phase in ("play", "replay"):
        assert all(lock[k] == v for k, v in runtime().items()), "source or runtime drift"
    cases = args.cache / identity
    if args.phase == "play":
        cases.mkdir(exist_ok=True, parents=True)
        todo = [i for i, s in enumerate(schedule) if not (cases / f"{s['board']}.json").exists()]
        with harness._single_thread_environment(), ProcessPoolExecutor(
            args.workers, initializer=harness._configure_worker
        ) as executor:
            futures = {executor.submit(play_pair, i): i for i in todo}
            for n, future in enumerate(as_completed(futures), 1):
                i = futures[future]
                r = future.result()
                check(r, schedule[i])
                target = cases / f"{r['board']}.json"
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(encode(r))
                os.replace(tmp, target)
                if n % 16 == 0:
                    print(f"Finished {COUNT - len(todo) + n}/{COUNT} board pairs", flush=True)
        rows = [json.loads((cases / f"{r['board']}.json").read_bytes()) for r in schedule]
        data = b"".join(encode(r) + b"\n" for r in rows)
        (HERE / "games.jsonl.gz").write_bytes(gzip.compress(data, mtime=0))
    raw = gzip.decompress((HERE / "games.jsonl.gz").read_bytes())
    rows = list(map(json.loads, raw.splitlines()))
    for row, expected in zip(rows, schedule, strict=True):
        check(row, expected)
    if args.phase == "replay":
        harness._configure_worker()
        for i in (0, 1):
            assert encode(harness.pair(i)) == encode(rows[i])
        json_output("replay-check.json", {"boards": [rows[i]["board"] for i in (0, 1)],
                                        "checked": "both complete public action/offer traces and terminal records",
                                        "journal_sha256": sha(raw), "freeze_sha256": identity})
        return
    report = {"games": 2 * len(rows), "journal_sha256": sha(raw),
              "freeze_sha256": identity, "fields": score(rows)}
    if args.phase == "play":
        json_output("summary.json", report)
    else:
        assert report == json.loads((HERE / "summary.json").read_bytes())
    print(json.dumps(report["fields"]["all"]), flush=True)


if __name__ == "__main__":
    main()
