"""Time stock and candidate actions on the same saved purchase menus."""

import argparse
import gzip
import hashlib
import json
import platform
import runpy
from pathlib import Path
from time import perf_counter_ns

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.public_turn_planner import _context_supported

HERE = Path(__file__).resolve().parent
EXPERIMENT = HERE.parent
DATA = EXPERIMENT.parents[2] / "datasets/stac-decisions-v1"
FORKS = EXPERIMENT / "card-forks"
ROUNDS = 16


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_gz(path):
    with gzip.open(path, "rt") as stream:
        yield from map(json.loads, stream)


def stac_cases(hashes):
    cases = []
    for split in ("development", "holdout"):
        decisions, labels = (
            DATA / split / name for name in ("decisions.jsonl.gz", "labels.jsonl.gz")
        )
        manifest = json.loads((DATA / split / "manifest.json").read_bytes())["file_sha256"]
        for path in (decisions, labels):
            hashes[f"{split}/{path.name}"] = sha(path)
            assert sha(path) == manifest[path.name]
        for row, label in zip(read_gz(decisions), read_gz(labels), strict=True):
            assert row["id"] == label["id"]
            if row["kind"] != "ordinary" or label["human_action"] is None:
                continue
            obs = row["observation"]
            options = [a["kind"] for a in obs["observation"]["legal_actions"]]
            if (
                "BUILD_SETTLEMENT" not in options
                or sum(options.count(k) for k in ("BUILD_CITY", "BUILD_SETTLEMENT")) < 2
            ):
                continue
            view = view_from_dict(obs)
            if _context_supported(view):
                cases.append((row["id"], view))
    assert len(cases) == 24
    return cases


def card_cases(hashes):
    path = FORKS / "boards.jsonl.gz"
    hashes["natural_forks"] = sha(path)
    cases = [(r["board"], view_from_dict(r["observation"])) for r in read_gz(path) if r["futures"]]
    assert len(cases) == 20
    return cases


def measure(cases, policy):
    players = {"stock": PlannerPolicy, "candidate": policy}
    samples = []
    for index, (case, view) in enumerate(cases):
        expected = {}
        for name, cls in players.items():
            action = cls().act(view)
            assert any(action is available for available in view.legal_actions)
            expected[name] = action
        row = {
            "id": case,
            "actions": {k: [a.kind, a.target] for k, a in expected.items()},
            "stock_ns": [],
            "candidate_ns": [],
        }
        for repeat in range(ROUNDS):
            order = ("candidate", "stock") if (index + repeat) % 2 else ("stock", "candidate")
            for name in order:
                actor = players[name]()
                start = perf_counter_ns()
                action = actor.act(view)
                elapsed = perf_counter_ns() - start
                assert action is expected[name]
                row[name + "_ns"].append(elapsed)
        samples.append(row)
    return samples


def timings(data):
    out = {}
    for sample, rows in data.items():
        baseline = np.array([r["stock_ns"] for r in rows])
        candidate = np.array([r["candidate_ns"] for r in rows])
        assert candidate.shape == baseline.shape == (len(rows), ROUNDS)
        ms = {
            "stock": baseline / 1e6,
            "candidate": candidate / 1e6,
            "paired_additional": (candidate - baseline) / 1e6,
        }
        out[sample] = {
            "positions": len(rows),
            "calls_each": int(baseline.size),
            "actions_changed": sum(
                r["actions"]["stock"] != r["actions"]["candidate"] for r in rows
            ),
            "ms": {
                key: dict(
                    zip(("median", "p95"), np.quantile(values, [0.5, 0.95]).tolist(), strict=True)
                )
                for key, values in ms.items()
            },
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("measure", "score"))
    args = parser.parse_args()
    path = HERE / "samples.json.gz"
    if args.mode == "measure":
        site_path = EXPERIMENT / "candidate.py"
        card_path = FORKS / "full-games/candidate.py"
        site = runpy.run_path(str(site_path))["ExpansionChoicePlanner"]
        card = runpy.run_path(str(card_path))["CardFirstPlanner"]
        sources = {
            "benchmark": sha(Path(__file__)),
            "site_candidate": sha(site_path),
            "card_candidate": sha(card_path),
        }
        site_views, card_views = stac_cases(sources), card_cases(sources)
        samples = {"site": measure(site_views, site), "card": measure(card_views, card)}
        report = {
            "sources": sources,
            "python": platform.python_version(),
            "machine": platform.machine(),
            "os": platform.system(),
            "os_release": platform.release(),
            "rounds": ROUNDS,
            "samples": samples,
        }
        raw = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
        path.write_bytes(gzip.compress(raw, mtime=0))
    result = timings(json.loads(gzip.decompress(path.read_bytes()))["samples"])
    summary = HERE / "summary.json"
    if args.mode == "measure":
        summary.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(summary.read_bytes())
    print(json.dumps(result))


if __name__ == "__main__":
    main()
