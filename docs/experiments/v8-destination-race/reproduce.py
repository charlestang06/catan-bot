"""Verify the public forecasts and native policy experiments in an isolated release checkout."""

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
PHASES = (
    ("forecast", "humans", "position", "roads", "spending"),
    ("forecast-trades", "calibration", "financing", "road-pairs"),
)


def lane(repo, name, mode, workers):
    base = repo / HERE.relative_to(ROOT)
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, (repo / "src", repo))),
        PYTHONDONTWRITEBYTECODE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )

    def call(file, *arguments, parallel=False):
        command = [sys.executable, str(base / name / file), *arguments]
        if parallel:
            command += ["--workers", str(workers)]
        print(name + "/" + file, *arguments, flush=True)
        subprocess.run(command, env=env, cwd=repo, check=True)

    def stage(file, action, label):
        call(file, action, "--stage", label, parallel=True)

    def confirmed(file):
        value = json.loads((base / name / file).read_bytes())
        return value.get("gate", value.get("advances", False))

    verify = "run" if mode == "run" else "check"
    if name == "forecast":
        for part in ("development", "holdout"):
            stage("capture.py", mode, part)
            stage("actions.py", verify, part)
            call("predictions.py", verify, "--stage", part)
        for file in ("score.py", "memory.py", "blockers.py"):
            call(file, verify)
    elif name == "humans":
        call("study.py", mode)
    elif name == "position":
        call("study.py", mode, parallel=True)
        call("card_choices.py", verify)
        if mode == "run":
            call("figure.py")
    elif name in ("roads", "road-pairs"):
        for st in ("archive", "screen"):
            stage("study.py", mode, st)
        if confirmed("screen-summary.json"):
            stage("study.py", mode, "confirmation")
        if name == "roads":
            call("anchor_futures.py", mode, parallel=True)
            for file in ("retained_site.py", "rival_response.py", "destinations.py"):
                call(file, verify)
        else:
            for st in ("archive", "screen"):
                call("audit.py", verify, "--stage", st)
            for file in ("existing_site.py", "site20.py"):
                call(file, verify)
    elif name == "spending":
        for file, start, prefix in (
            ("study.py", ("screen",), ""),
            ("repair.py", ("reused", "screen"), "repair-"),
        ):
            for st in start:
                stage(file, mode, st)
            if confirmed(prefix + "screen-summary.json"):
                stage(file, mode, "confirmation")
            stage(file, mode, "futures")
        for file in (
            "observations.py",
            "prior_positions.py",
            "edge39.py",
            "root_audit.py",
            "winning_case.py",
            "veto.py",
        ):
            call(file, verify)
        for st in ("collect", "forks"):
            stage("direct/forks.py", mode, st)
    elif name == "forecast-trades":
        call("fresh.py", mode, parallel=True)
        if mode == "run":
            # This is a disposable checkout. The fitter requires an unpublished lock.
            (base / name / "freeze.json").unlink()
            call("evaluate.py", "train")
        call("evaluate.py", mode)
        for file in ("receipts.py", "replication.py"):
            call(file, verify)
    elif name == "calibration":
        if mode == "run":
            call("study.py", "fit")
        call("study.py", "evaluate" if mode == "run" else "check")
        call("choice_pairs.py", verify)
    elif name == "financing":
        call("study.py", mode, parallel=True)
        call("trade_forks.py", mode, parallel=True)


def body(p):
    return gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("check", "replay", "run"))
    p.add_argument("--studies", nargs="+", choices=sum(PHASES, ()), default=sum(PHASES, ()))
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    p.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    args = p.parse_args()
    selected = set(args.studies)
    with tempfile.TemporaryDirectory(prefix="colonist-destination-race-reproduce-") as temp:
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
        subprocess.run(["git", "checkout", "--quiet", "--detach", "63b5c19e"], cwd=repo, check=True)
        dest = repo / HERE.relative_to(ROOT)
        shutil.copytree(HERE, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with ThreadPoolExecutor(args.jobs) as pool:
            for phase in PHASES:
                batch = [
                    pool.submit(lane, repo, n, args.mode, args.workers)
                    for n in phase
                    if n in selected
                ]
                for fut in batch:
                    fut.result()
        if selected == set(sum(PHASES, ())):
            subprocess.run(
                [sys.executable, str(dest / "audit.py"), "run" if args.mode == "run" else "check"],
                cwd=repo,
                check=True,
            )
        if args.mode == "run":
            for p in dest.rglob("*"):
                if p.is_file() and p.name.endswith((".json", ".jsonl.gz", ".png")):
                    expected = HERE / p.relative_to(dest)
                    if not expected.is_file() or body(expected) != body(p):
                        raise ValueError(f"Regenerated evidence differs at {p.relative_to(dest)}")
    print("Verified", ", ".join(args.studies), flush=True)


if __name__ == "__main__":
    main()
