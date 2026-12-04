"""Compile the desktop bridge and play one offline game through the JSettlers server."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
JAR_SHA256 = "88d31577d12242cccf5b44ba378ec70a8ac51fac1359d89ed471c1e0068c2844"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archived_runtime(output):
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
    from prepare_e2e_v9 import prepare

    from colonist_rl.e2e_v9 import V9_HASH_SEED, verify_v9_tree

    frozen = prepare(output / "v9")
    # Compile and run the exact market and native bridge used in the published game.
    snapshot = output / "source"
    hashes = json.loads((HERE / "receipt.json").read_text())["source"]["files"]
    with ZipFile(HERE.parent / "reference/purchase-market-v1-native-sources.zip") as archive:
        if sorted(archive.namelist()) != sorted(hashes):
            raise ValueError("archived V1 source list differs from the native receipt")
        for relative, expected in hashes.items():
            data = archive.read(relative)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"archived V1 source differs from the native receipt: {relative}")
            target = snapshot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    metadata = {
        "release": verify_v9_tree(frozen / "colonist_rl"),
        "jsettlers_jar_sha256": JAR_SHA256,
        "hash_seed": V9_HASH_SEED,
        "files": hashes,
    }
    worker = snapshot / "integrations/jsettlers/dynamic_worker.py"
    return frozen, sorted(snapshot.rglob("*.java")), [f"-Dcatan.dynamicWorker={worker}"], metadata


def negotiated_runtime():
    java = [
        *sorted((ROOT / "integrations/jsettlers/java/colonist/jsettlers").glob("*.java")),
        HERE / "NativeMatch.java",
    ]
    package = ROOT / "src/colonist_rl"
    sources = [
        *java,
        package / "dynamic_market.py",
        package / "dynamic_trade_policy.py",
        package / "negotiated_pricing.py",
        package / "planner/v9_presets.py",
        package / "adapters/jsettlers.py",
        package / "adapters/jsettlers_market.py",
    ]
    metadata = {
        "practice_opponent": "v9-negotiated",
        "jsettlers_jar_sha256": JAR_SHA256,
        "hash_seed": "917406",
        "files": {str(path.relative_to(ROOT)): digest(path) for path in sources},
    }
    return ROOT / "src", java, [], metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="a new directory for the game and build")
    parser.add_argument(
        "--jar", type=Path, default=ROOT / "runs/jsettlers/jsettlers-2.6.10-full.jar"
    )
    parser.add_argument(
        "--negotiated-pricing", action="store_true", help="run the checkout's V2 Practice workers"
    )
    args = parser.parse_args()
    jar = args.jar.resolve()
    if digest(jar) != JAR_SHA256:
        raise ValueError("expected the official JSettlers 2.6.10 full JAR")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if args.negotiated_pricing:
        opponent = "v9-negotiated"
        pythonpath, java, properties, metadata = negotiated_runtime()
    else:
        opponent = "v9-dynamic"
        pythonpath, java, properties, metadata = archived_runtime(output)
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
            *map(str, java),
        ],
        check=True,
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(pythonpath),
        "PYTHONHASHSEED": metadata["hash_seed"],
        "CATAN_PRACTICE_OPPONENT": opponent,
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
                *properties,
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

    summarize(output, output, opponent=opponent)


if __name__ == "__main__":
    main()
