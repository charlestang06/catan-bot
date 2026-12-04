"""Run and verify one classic desktop Practice game with a V10 worker in each seat."""

import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
JAR_SHA = "88d31577d12242cccf5b44ba378ec70a8ac51fac1359d89ed471c1e0068c2844"
MODEL = "v9-neural-economic-value+robber-forecast+discard-value+v10-opening-market+v10-race+v10-contingent-market"


def check(output, jar):
    if hashlib.sha256(jar.read_bytes()).hexdigest() != JAR_SHA:
        raise ValueError("Expected the official JSettlers2 2.6.10 full JAR")
    classes = output / "classes"
    classes.mkdir(parents=True)
    replays = output / "replays"
    replays.mkdir()
    sources = sorted((ROOT / "integrations/jsettlers/java/colonist/jsettlers").glob("*.java"))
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
            *map(str, sources),
            str(Path(__file__).with_name("NativeV10.java")),
        ],
        check=True,
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONHASHSEED": "917406",
        "CATAN_PRACTICE_OPPONENT": "v10",
        "CATAN_TRACE": "true",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
    }
    with (output / "server.log").open("w") as log:
        subprocess.run(
            [
                "java",
                "-Djava.awt.headless=true",
                "-Dcatan.trace=true",
                f"-Dcatan.python={sys.executable}",
                "-cp",
                os.pathsep.join((str(classes), str(jar))),
                "NativeV10",
                str(replays),
            ],
            cwd=output,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=1200,
            check=True,
        )
    (journal_file,) = replays.glob("practice-*.jsonl")
    journal = journal_file.read_bytes()
    transcript = (output / "server.log").read_text()
    workers = sorted(
        re.findall(
            r"^Catan Practice seat=(\d+) policy=(\S+) model=(\S+)$", transcript, re.MULTILINE
        )
    )
    if workers != [(str(i), "DesktopMarketPolicy", MODEL) for i in range(4)]:
        raise ValueError(f"Expected four combined V10 workers, got {workers}")
    if (
        "fell back" in transcript
        or "Traceback" in transcript
        or "Server shutdown completed." not in transcript
    ):
        raise ValueError("A worker failed or the native server did not shut down")
    rows = [json.loads(line) for line in journal.splitlines()]
    start, finish = rows[0], rows[-1]
    if start["practice_opponent"] != "v10" or start["robots"] != [True] * 4:
        raise ValueError("Native roster does not match V10")
    if finish["type"] != "finish" or finish["scores"][finish["winner"]] < start["target"]:
        raise ValueError("Native referee did not record a winning score")
    offers = [r for r in rows if r["type"] == "offer"]
    peak = max(Counter((r["turn"], r["seat"]) for r in offers).values(), default=0)
    if peak > 3:
        raise ValueError("A worker exceeded the three-offer budget")
    receipt = {
        "engine": "JSettlers2 2.6.10",
        "jar_sha256": JAR_SHA,
        "selector": start["practice_opponent"],
        "model": MODEL,
        "native_seats_with_model": [int(seat) for seat, _, _ in workers],
        "worker_fallbacks": 0,
        "server_shutdown_completed": True,
        "target": start["target"],
        "turns": finish["turn"],
        "native_winner": finish["winner"],
        "final_scores": finish["scores"],
        "offers": len(offers),
        "multi_recipient_offers": sum(sum(r["to"]) > 1 for r in offers),
        "maximum_offers_per_turn": peak,
        "settled_player_trades": sum(r["type"] == "trade" for r in rows),
        "journal_sha256": hashlib.sha256(journal).hexdigest(),
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    (output / "public-replay.jsonl.gz").write_bytes(gzip.compress(journal, mtime=0))
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh output directory")
    parser.add_argument(
        "--jar", type=Path, default=ROOT / "runs/jsettlers/jsettlers-2.6.10-full.jar"
    )
    args = parser.parse_args()
    check(args.output.resolve(), args.jar.resolve())
