"""Compile the desktop bridge and play one offline game through the JSettlers server."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
JAR_SHA256 = "88d31577d12242cccf5b44ba378ec70a8ac51fac1359d89ed471c1e0068c2844"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="a new directory for the game and build")
    parser.add_argument(
        "--jar", type=Path, default=ROOT / "runs/jsettlers/jsettlers-2.6.10-full.jar"
    )
    args = parser.parse_args()
    jar = args.jar.resolve()
    if digest(jar) != JAR_SHA256:
        raise ValueError("expected the official JSettlers 2.6.10 full JAR")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
    from prepare_e2e_v9 import prepare

    from colonist_rl.e2e_v9 import V9_HASH_SEED, verify_v9_tree

    frozen = prepare(output / "v9")
    sources = [
        HERE / "NativeMatch.java",
        HERE / "run.py",
        ROOT / "src/colonist_rl/dynamic_market.py",
        ROOT / "src/colonist_rl/dynamic_trade_policy.py",
        ROOT / "src/colonist_rl/adapters/jsettlers_market.py",
        ROOT / "integrations/jsettlers/dynamic_worker.py",
        *sorted((ROOT / "integrations/jsettlers/java/colonist/jsettlers").glob("*.java")),
    ]
    # Workers import their market sources relative to their own location.
    # Snapshot these and the compiled inputs together before starting the server.
    snapshot = output / "source"
    hashes = {}
    for source in sources:
        relative = source.relative_to(ROOT)
        target = snapshot / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        hashes[str(relative)] = digest(target)
    metadata = {
        "release": verify_v9_tree(frozen / "colonist_rl"),
        "jsettlers_jar_sha256": JAR_SHA256,
        "hash_seed": V9_HASH_SEED,
        "files": hashes,
    }
    (output / "source.json").write_text(json.dumps(metadata, indent=2) + "\n")
    classes = output / "classes"
    classes.mkdir()
    subprocess.run(
        [
            "javac",
            "--release",
            "8",
            "-encoding",
            "UTF-8",
            "-cp",
            str(jar),
            "-d",
            str(classes),
            *map(str, sorted(snapshot.rglob("*.java"))),
        ],
        check=True,
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(frozen),
        "PYTHONHASHSEED": V9_HASH_SEED,
        "CATAN_PRACTICE_OPPONENT": "v9-dynamic",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
    }
    with (output / "server.log").open("w") as log:
        subprocess.run(
            [
                "java",
                "-Djava.awt.headless=true",
                f"-Dcatan.python={sys.executable}",
                f"-Dcatan.dynamicWorker={snapshot / 'integrations/jsettlers/dynamic_worker.py'}",
                "-Dcatan.trace=true",
                "-cp",
                os.pathsep.join((str(classes), str(jar))),
                "NativeMatch",
                str(output / "replays"),
            ],
            cwd=output,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=1800,
        )
    from audit import summarize

    summarize(output, output)


if __name__ == "__main__":
    main()
