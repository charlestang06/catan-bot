"""Verify the purchase forecasts and historical port decision against their pinned players."""

import argparse
import gzip
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
STUDY = HERE.parent.relative_to(ROOT)
FIXTURE = Path("tests/fixtures/rival_purchase_port_offer.json.gz")


def run(repo, filename, *args):
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, (repo / "src", repo))),
        PYTHONDONTWRITEBYTECODE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
    )
    subprocess.run(
        [sys.executable, str(repo / STUDY / "checks" / filename), *args],
        env=env,
        cwd=repo,
        check=True,
    )


def body(p):
    return gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("check", "replay", "run"))
    p.add_argument("--workers", type=int, choices=range(1, 17), default=3)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="colonist-rival-purchase-forecasts-") as tmp:
        for name, rev in (("release", "89209e3d"), ("archive", "63b5c19e")):
            repo = Path(tmp) / name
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
            subprocess.run(["git", "checkout", "--quiet", "--detach", rev], cwd=repo, check=True)
            dest = repo / STUDY
            for sub in ("checks", "arena"):
                shutil.copytree(
                    HERE.parent / sub,
                    dest / sub,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
            for module in ("rival_purchase", "rival_destination", "rival_response"):
                file = Path("src/colonist_rl/planner") / (module + ".py")
                shutil.copy2(ROOT / file, repo / file)
            if name == "release":
                for stage in ("development", "holdout"):
                    if args.mode != "check":
                        run(
                            repo,
                            "next_purchase.py",
                            "capture" if args.mode == "run" else "replay",
                            "--stage",
                            stage,
                            "--workers",
                            str(args.workers),
                        )
                run(repo, "next_purchase.py", "run" if args.mode == "run" else "check")
            else:
                previous = Path("docs/experiments/v8-destination-race")
                shutil.copytree(
                    ROOT / previous,
                    repo / previous,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
                shutil.copy2(ROOT / FIXTURE, repo / FIXTURE)
                if args.mode == "run":
                    run(repo, "site47.py", "capture")
                run(repo, "site47.py", args.mode, "--workers", str(args.workers))
                assert body(repo / FIXTURE) == body(ROOT / FIXTURE)
            if args.mode == "run":
                for journal in (dest / "checks").iterdir():
                    if journal.suffix in (".gz", ".json"):
                        assert body(journal) == body(HERE / journal.name), journal.name


if __name__ == "__main__":
    main()
