"""Run one official four-bot JSettlers Practice game and verify the observed worker identities."""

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
PREVIOUS = ROOT / "docs/experiments/v10/native"
JAR_SHA = json.loads((PREVIOUS / "receipt.json").read_bytes())["jar_sha256"]
WORKER = re.compile(rb"^Catan Practice seat=(\d+) policy=(\S+) model=(\S+)$", re.MULTILINE)


def verify(journal, transcript, selector, identity):
    """Use the server's four occupied seats and final scores, and all four Python startup reports."""
    rows = [json.loads(line) for line in journal.splitlines()]
    kinds = Counter(row["type"] for row in rows)
    if (
        kinds["start"] != 1
        or kinds["finish"] != 1
        or rows[0]["type"] != "start"
        or rows[-1]["type"] != "finish"
    ):
        raise ValueError("expected one complete native game")
    start, finish = rows[0], rows[-1]
    if (
        start["practice_opponent"] != selector
        or start["target"] != 10
        or start["occupied"] != [True] * 4
        or start["robots"] != [True] * 4
    ):
        raise ValueError("wrong native selector, victory target or robot roster")
    scores, winner = finish["scores"], finish["winner"]
    if len(scores) != 4 or type(winner) is not int or winner not in range(4) or scores[winner] < 10:
        raise ValueError("server did not record a native ten-point victory")
    workers = sorted(WORKER.findall(transcript))
    if workers != [(str(s).encode(), b"DesktopMarketPolicy", identity.encode()) for s in range(4)]:
        raise ValueError(f"wrong seat policy or model: {workers!r}")
    if b"fell back" in transcript.lower() or b"Traceback" in transcript:
        raise ValueError("a native worker failed or fell back")
    if (
        b"Server shutdown completed." not in transcript
        or b"All Robot-only games have finished" not in transcript
    ):
        raise ValueError("server did not complete its scheduled robot game and shut down")
    offers = [r for r in rows if r["type"] == "offer"]
    peak = max(Counter((r["turn"], r["seat"]) for r in offers).values(), default=0)
    if peak > 3:
        raise ValueError("three-offer budget exceeded")
    return {
        "engine": "JSettlers2 2.6.10",
        "jar_sha256": JAR_SHA,
        "selector": selector,
        "model": identity,
        "native_seats_with_model": [int(s) for s, _, _ in workers],
        "worker_fallbacks": 0,
        "server_shutdown_completed": True,
        "target": 10,
        "native_winner": winner,
        "final_scores": scores,
        "turns": finish["turn"],
        "offers": len(offers),
        "maximum_offers_per_turn": peak,
        "settled_player_trades": kinds["trade"],
        "multi_recipient_offers": sum(sum(r["to"]) > 1 for r in offers),
        "journal_sha256": hashlib.sha256(journal).hexdigest(),
        "server_log_sha256": hashlib.sha256(transcript).hexdigest(),
    }


def check(output, jar, selector, identity):
    if hashlib.sha256(jar.read_bytes()).hexdigest() != JAR_SHA:
        raise ValueError("expected the official JSettlers2 2.6.10 full JAR")
    output.mkdir(parents=True, exist_ok=False)
    classes, replays = output / "classes", output / "replays"
    classes.mkdir()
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
            str(PREVIOUS / "NativeV10.java"),
        ],
        check=True,
    )
    env = dict(
        os.environ,
        PYTHONPATH=str(ROOT / "src"),
        PYTHONHASHSEED="917406",
        CATAN_TRACE="true",
        CATAN_PRACTICE_OPPONENT=selector,
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
    )
    transcript_path = output / "server.log"
    with transcript_path.open("wb") as log:
        subprocess.run(
            [
                "java",
                "-Djava.awt.headless=true",
                "-Dcatan.trace=true",
                f"-Dcatan.python={sys.executable}",
                "-cp",
                os.pathsep.join(map(str, (classes, jar))),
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
    (replay,) = replays.glob("practice-*.jsonl")
    journal, transcript = replay.read_bytes(), transcript_path.read_bytes()
    receipt = verify(journal, transcript, selector, identity)
    (output / "public-replay.jsonl.gz").write_bytes(gzip.compress(journal, mtime=0))
    (output / "server.log.gz").write_bytes(gzip.compress(transcript, mtime=0))
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="new directory for the build, referee journal and worker evidence"
    )
    parser.add_argument("--selector", required=True, help="native Practice opponent selector")
    parser.add_argument(
        "--expected-identity",
        required=True,
        help="complete policy-plus-market identity expected from every seat",
    )
    parser.add_argument(
        "--jar", type=Path, default=ROOT / "runs/jsettlers/jsettlers-2.6.10-full.jar"
    )
    args = parser.parse_args()
    check(args.output.resolve(), args.jar.resolve(), args.selector, args.expected_identity)
