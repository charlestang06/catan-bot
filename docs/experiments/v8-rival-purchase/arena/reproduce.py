"""Verify the arena from its pinned gameplay sources, including in a newer checkout."""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("check", "replay", "run"))
    p.add_argument("--workers", type=int, choices=range(1, 17), default=5)
    args = p.parse_args()
    freeze = json.loads((HERE / "freeze.json").read_bytes())
    correction = json.loads((HERE / "correction.json").read_bytes())
    initial = (HERE / "freeze-initial.json").read_bytes()
    assert hashlib.sha256(initial).hexdigest() == correction["initial_freeze"]
    before = json.loads(initial)["files"]
    module = "src/colonist_rl/planner/rival_destination.py"
    assert before[module] == correction["initial_controller"]
    assert freeze["files"] == {**before, module: correction["corrected_controller"]}
    with tempfile.TemporaryDirectory(prefix="colonist-rival-purchase-reproduce-") as working:
        repo = Path(working).resolve() / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", "--shared", "--no-checkout", str(ROOT), str(repo)],
            check=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", "--detach", freeze["release"]], cwd=repo, check=True
        )
        for name in freeze["files"]:
            if name.startswith("src/"):
                shutil.copyfile(ROOT / name, repo / name)
        dest = repo / HERE.relative_to(ROOT)
        shutil.copytree(HERE, dest, ignore=shutil.ignore_patterns("__pycache__"))
        env = dict(
            os.environ,
            PYTHONPATH=os.pathsep.join(map(str, (repo / "src", repo))),
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            VECLIB_MAXIMUM_THREADS="1",
        )

        def call(file, *parameters):
            subprocess.run(
                [sys.executable, str(dest / file), *parameters], cwd=repo, env=env, check=True
            )

        call("native.py", "assign")
        call("reference.py", "check")
        for stage in ("screen", "confirmation"):
            if (
                stage == "confirmation"
                and not json.loads((dest / "screen-summary.json").read_bytes())["advance_combined"]
            ):
                assert not (HERE / "confirmation-games.jsonl.gz").exists()
                continue
            if args.mode == "run":
                call("native.py", "stock", "--stage", stage, "--workers", str(args.workers))
            call("study.py", args.mode, "--stage", stage, "--workers", str(args.workers))
            if args.mode == "run":
                for name in (
                    stage + "-summary.json",
                    stage + "-stock.jsonl.gz",
                    stage + "-games.jsonl.gz",
                ):
                    saved, rebuilt = (HERE / name).read_bytes(), (dest / name).read_bytes()
                    if name.endswith(".gz"):
                        saved, rebuilt = gzip.decompress(saved), gzip.decompress(rebuilt)
                    assert saved == rebuilt, name

        if args.mode == "run":
            call("coverage.py", "run", "--workers", str(args.workers))
            for name in ("coverage-summary.json", "coverage.jsonl.gz"):
                saved, rebuilt = (HERE / name).read_bytes(), (dest / name).read_bytes()
                if name.endswith(".gz"):
                    saved, rebuilt = gzip.decompress(saved), gzip.decompress(rebuilt)
                assert rebuilt == saved
        call("coverage.py", "replay" if args.mode == "replay" else "check")
        for file, outputs in (
            ("stock_offers.py", ("stock-offers.jsonl.gz", "stock-offers-summary.json")),
            ("exposed_offers.py", ("exposed-offers.json",)),
            ("site3.py", ("site3.json",)),
        ):
            call(file, "run" if args.mode == "run" else "check")
            if args.mode == "run":
                for name in outputs:
                    saved, rebuilt = (HERE / name).read_bytes(), (dest / name).read_bytes()
                    if name.endswith(".gz"):
                        saved, rebuilt = gzip.decompress(saved), gzip.decompress(rebuilt)
                    assert saved == rebuilt, name


if __name__ == "__main__":
    main()
