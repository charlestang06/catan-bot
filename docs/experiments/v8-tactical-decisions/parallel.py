"""Run or verify independent tactical studies concurrently from their frozen schedules."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
POLICIES = {
    "roads": ("roads/study.py", "screen", "screen-games.jsonl.gz", ("roads",)),
    "monopoly": ("monopoly/study.py", "screen", "screen-games.jsonl.gz", ("payout",)),
    "robber": ("robber/experiment.py", "screen", "screen-games.jsonl.gz", ("uniform", "belief")),
    "completed_funding": (
        "roads/funding_study.py",
        "independent",
        "funding-independent-games.jsonl.gz",
        ("roads",),
    ),
}
STUDIES = (*POLICIES, "affordability", "human", "followthrough")


def qualifies(file, arms):
    """Each lane independently checks its frozen threshold when opening its reserve."""
    with gzip.open(file, "rt") as stream:
        rows = list(map(json.loads, stream))
    for arm in arms:
        net = {"mixed": 0, "peers": 0}
        changed = 0
        for r in rows:
            challenger = r.get("arms", r)[arm]
            seat = r["seat"]
            net[r["field"]] += int(challenger["winner"] == seat) - int(r["stock"]["winner"] == seat)
            changed += challenger["trace"] != r["stock"]["trace"]
        if changed >= 4 and min(net.values()) >= 0 and sum(net.values()) >= 2:
            return True
    return False


def invoke(checkout, script, mode, workers=None, stage=None):
    env = dict(os.environ)
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, (checkout / "src", checkout))),
        PYTHONDONTWRITEBYTECODE="1",
        VECLIB_MAXIMUM_THREADS="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
    cmd = [sys.executable, str(script), mode]
    if stage:
        cmd.extend(("--stage", stage))
    if mode == "run" and workers is not None:
        cmd.extend(("--workers", str(workers)))
    print(f"{script.parent.name}/{script.name} {mode} {stage or ''}", flush=True)
    subprocess.run(cmd, check=True, cwd=checkout, env=env)


def study(checkout, name, mode, workers):
    directory = checkout / HERE.relative_to(ROOT)
    if name == "followthrough":
        for stage in ("known", "independent"):
            invoke(checkout, directory / name / "study.py", mode, workers, stage)
        for script in ("trace_site.py", "city_or_site.py"):
            invoke(checkout, directory / name / script, "check" if mode == "replay" else mode)
        return
    if name == "human":
        invoke(
            checkout,
            directory / "human/check_hands.py",
            "check" if mode == "replay" else mode,
        )
        return
    if name == "affordability":
        invoke(checkout, directory / "affordability/study.py", mode, workers)
        invoke(
            checkout,
            directory / "affordability/compare_victims.py",
            "check" if mode == "replay" else mode,
        )
        return
    path, first, journal, arms = POLICIES[name]
    script = directory / path
    invoke(checkout, script, mode, workers, first)
    if name == "monopoly":
        invoke(checkout, script, mode, workers, "archive")
    if qualifies(script.parent / journal, arms):
        invoke(checkout, script, mode, workers, "confirmation")


def run_all(checkout, selected, args):
    directory = checkout / HERE.relative_to(ROOT)
    subprocess.run(
        [
            "git",
            "clone",
            "--quiet",
            "--local",
            "--shared",
            "--no-checkout",
            str(ROOT),
            str(checkout),
        ],
        check=True,
    )
    subprocess.run(["git", "checkout", "--quiet", "--detach", "262e7104"], cwd=checkout, check=True)
    shutil.copytree(HERE, directory, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    failures = []
    with ThreadPoolExecutor(args.jobs) as pool:
        tasks = {
            pool.submit(study, checkout, n, args.mode, args.workers): n
            for n in selected
            if n != "followthrough"
        }
        for future in as_completed(tasks):
            exc = future.exception()
            if exc is not None:
                failures.append(f"{tasks[future]}: {exc}")
    if failures:
        raise SystemExit("\n".join(failures))
    if "completed_funding" in selected:
        # The shared comparison reads the original road screen's qualifying menus.
        invoke(
            checkout,
            directory / POLICIES["completed_funding"][0],
            args.mode,
            args.workers,
            "shared",
        )
    if "followthrough" in selected:
        # The input cases are selected from the completed road-panel journals.
        study(checkout, "followthrough", args.mode, args.workers)
    if set(selected) == set(STUDIES):
        mode = "run" if args.mode == "run" else "check"
        subprocess.run(
            [sys.executable, str(directory / "audit.py"), mode], cwd=checkout, check=True
        )
    if args.mode == "run":
        # Only publish the full-game journals and summaries produced by these runs.
        files = []
        for name in selected:
            if name in POLICIES:
                path, first, _, _ = POLICIES[name]
                folder = directory / Path(path).parent
                prefix = "funding-" if name == "completed_funding" else ""
                stages = [first, "confirmation"]
                if name in ("completed_funding", "monopoly"):
                    stages.append("shared" if name == "completed_funding" else "archive")
                files.extend(
                    folder / f"{prefix}{stage}-{file}"
                    for stage in stages
                    for file in ("games.jsonl.gz", "summary.json")
                )
            elif name == "followthrough":
                files.extend(
                    directory / name / f"{stage}-{file}"
                    for stage in ("known", "independent")
                    for file in ("games.jsonl.gz", "summary.json")
                )
                files.extend(directory / name / f for f in ("trace-site.json", "city-or-site.json"))
            else:
                journal = "decisions.jsonl.gz" if name == "human" else "boards.jsonl.gz"
                files.extend(directory / name / f for f in (journal, "summary.json"))
                if name == "affordability":
                    files.append(directory / name / "victim-rankings.json")
        if set(selected) == set(STUDIES):
            files.append(directory / "scoreboard.json")
        for source in files:
            if source.is_file():
                destination = HERE / source.relative_to(directory)
                if not destination.exists() or source.read_bytes() != destination.read_bytes():
                    with tempfile.NamedTemporaryFile(
                        dir=destination.parent, delete=False
                    ) as stream:
                        stream.write(source.read_bytes())
                    os.replace(stream.name, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check", "replay"))
    parser.add_argument("--studies", choices=STUDIES, nargs="+", default=STUDIES)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    selected = list(dict.fromkeys(args.studies))
    with tempfile.TemporaryDirectory(prefix="colonist-tactical-") as temp:
        run_all(Path(temp) / "repo", selected, args)


if __name__ == "__main__":
    main()
