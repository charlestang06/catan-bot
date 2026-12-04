"""Reproduce the paired experiments with the exact released game and prior replay inputs."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PANEL = {
    "award": ("award/run.py", "", "roads"),
    "ledger": ("award/ledger.py", "ledger-", "roads"),
    "purchases": ("purchases/experiment.py", "", "candidate"),
    "claim": ("claim/study.py", "", "claim"),
    "search": ("search/experiment.py", "", "roads"),
}
STUDIES = (*PANEL, "horizon", "humans", "human-fork")


def qualifies(path, arm):
    rows = list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
    delta = {"peers": 0, "mixed": 0}
    changed = 0
    for r in rows:
        old, new = r["stock"], r[arm]
        delta[r["field"]] += int(new["winner"] == r["seat"]) - int(old["winner"] == r["seat"])
        changed += new["trace"] != old["trace"]
    return changed >= 4 and min(delta.values()) >= 0 and sum(delta.values()) >= 2


def run_study(repo, name, mode, workers):
    base = repo / HERE.relative_to(ROOT)
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, (repo / "src", repo))),
        PYTHONDONTWRITEBYTECODE="1",
        VECLIB_MAXIMUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )

    def invoke(script, *args, parallel=False):
        command = [sys.executable, str(base / script), *args]
        if parallel:
            command.extend(("--workers", str(workers)))
        print(script, " ".join(args), flush=True)
        subprocess.run(command, cwd=repo, env=env, check=True)

    if name == "humans":
        invoke("humans/study.py", "run" if mode == "run" else "check")
        invoke("human_choices.py", "run" if mode == "run" else "check")
        return
    if name in ("horizon", "human-fork"):
        invoke(f"{name}/study.py", mode, parallel=True)
        return
    script, prefix, arm = PANEL[name]
    for stage in ("screen", "confirmation"):
        if stage == "confirmation" and not qualifies(
            (base / script).parent / f"{prefix}screen-games.jsonl.gz", arm
        ):
            continue
        invoke(script, mode, "--stage", stage, parallel=True)
    if name in ("award", "ledger"):
        invoke(script, mode, "--stage", "archive", parallel=True)
        if name == "award":
            invoke(script, mode, "--stage", "futures", parallel=True)
            invoke("award/ownership.py", mode, parallel=True)
            invoke("award/fork_ties.py", mode, parallel=True)
    elif name == "purchases":
        invoke(script, "anchor")
        invoke("purchases/anchor_delivery.py", "run" if mode == "run" else "check")
        if mode in ("run", "replay"):
            invoke(script, "forks", parallel=True)
        invoke("purchases/opportunities.py", "run" if mode == "run" else "check")
        invoke("purchases/switch_delivery.py", "run" if mode == "run" else "check")
        invoke("purchases/rival_reply.py", "run" if mode == "run" else "check")
    elif name == "claim":
        for diagnostic in ("mechanics", "prepayment", "protected_case"):
            invoke(f"claim/{diagnostic}.py", "run" if mode == "run" else "check")
    elif name == "search":
        invoke(script, mode, "--stage", "archive", parallel=True)


def contents(path):
    raw = path.read_bytes()
    return gzip.decompress(raw) if path.name.endswith(".gz") else raw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--studies", choices=STUDIES, nargs="+", default=STUDIES)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    p.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    args = p.parse_args()
    selected = list(dict.fromkeys(args.studies))
    with tempfile.TemporaryDirectory(prefix="colonist-road-continuations-check-") as temp:
        repo = Path(temp).resolve() / "repo"
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--local",
                "--shared",
                "--no-checkout",
                str(ROOT),
                str(repo),
            ],
            check=True,
        )
        subprocess.run(["git", "checkout", "--quiet", "--detach", "262e7104"], cwd=repo, check=True)
        subprocess.run(
            [
                "git",
                "restore",
                "--source",
                "a0d5f6c8",
                "--worktree",
                "--",
                "docs/experiments/v8-tactical-decisions",
            ],
            cwd=repo,
            check=True,
        )
        if {"human-fork", "search"}.intersection(selected):
            subprocess.run(
                [
                    "git",
                    "restore",
                    "--source",
                    "8e53e2ef",
                    "--worktree",
                    "--",
                    "docs/experiments/army-purchase-continuations/candidate.py",
                ],
                cwd=repo,
                check=True,
            )
        dest = repo / HERE.relative_to(ROOT)
        shutil.copytree(HERE, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with ThreadPoolExecutor(args.jobs) as pool:
            tasks = [pool.submit(run_study, repo, n, args.mode, args.workers) for n in selected]
            for f in tasks:
                f.result()
        if set(selected) == set(STUDIES):
            subprocess.run(
                [sys.executable, str(dest / "audit.py"), "run" if args.mode == "run" else "check"],
                cwd=repo,
                check=True,
            )
        if args.mode == "run":
            for path in dest.rglob("*"):
                if path.is_file() and path.name.endswith((".json", ".jsonl.gz")):
                    reference = HERE / path.relative_to(dest)
                    if not reference.is_file() or contents(reference) != contents(path):
                        raise ValueError(
                            f"Regenerated evidence differs from the published file {path.relative_to(dest)}"
                        )
    print("Verified", ", ".join(selected), flush=True)


if __name__ == "__main__":
    main()
