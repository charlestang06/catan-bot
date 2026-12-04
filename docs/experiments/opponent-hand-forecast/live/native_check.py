"""Run a headless Practice game and verify real forecast-based offers against its public journal."""

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
JAR_SHA256 = "88d31577d12242cccf5b44ba378ec70a8ac51fac1359d89ed471c1e0068c2844"
BASE = "v9-neural-economic-value+robber-forecast+discard-value"
MODELS = {
    "v9-hand-forecast": BASE + "+purchase-market-v1+hand-forecast",
    "v10-hand-forecast": BASE + "+v10-opening-market+v10-race+v10-contingent-market+hand-forecast",
}


def source_identity():
    """Bind worker code, weights, Java protocol translator and the referee launcher."""
    paths = sorted(path for path in (ROOT / "src" / "colonist_rl").rglob("*")
                   if path.suffix in {".py", ".json", ".npz", ".pt"}
                   and path.name != "scaling_study.py")
    paths.extend(sorted((ROOT / "integrations/jsettlers/java").rglob("*.java")))
    paths.append(ROOT / "docs/experiments/v10/native/NativeV10.java")
    hashes = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in paths}
    manifest = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(manifest).hexdigest(), hashes


def run(output, jar, selector):
    if hashlib.sha256(jar.read_bytes()).hexdigest() != JAR_SHA256:
        raise ValueError("Expected the official JSettlers2 2.6.10 full JAR")
    frozen, hashes = source_identity()
    classes = output / "classes"
    classes.mkdir(parents=True)
    (output / "native-source-manifest.json").write_text(json.dumps(hashes, indent=2, sort_keys=True) + "\n")
    replays = output / "replays"
    replays.mkdir()
    sources = sorted((ROOT / "integrations/jsettlers/java/colonist/jsettlers").glob("*.java"))
    referee = ROOT / "docs/experiments/v10/native/NativeV10.java"
    subprocess.run(["javac", "--release", "8", "-encoding", "UTF-8", "-cp", str(jar), "-d",
                    str(classes), *map(str, sources), str(referee)], check=True)
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONHASHSEED": "917406",
           "CATAN_PRACTICE_OPPONENT": selector, "CATAN_TRACE": "true", "OMP_NUM_THREADS": "1",
           "OPENBLAS_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1"}
    with (output / "server.log").open("w") as log:
        subprocess.run(["java", "-Djava.awt.headless=true", "-Dcatan.trace=true",
                        f"-Dcatan.python={sys.executable}", "-cp", os.pathsep.join(map(str, (classes, jar))),
                        "NativeV10", str(replays)], cwd=output, env=env, stdout=log,
                       stderr=subprocess.STDOUT, timeout=1200, check=True)
    if source_identity()[0] != frozen:
        raise ValueError("Worker sources, model weights or Java sources changed during this game")
    verify(output, selector, frozen)


def verify(output, selector, frozen):
    transcript = (output / "server.log").read_text()
    workers = sorted(re.findall(r"^Catan Practice seat=(\d+) policy=(\S+) model=(\S+)$",
                                transcript, re.MULTILINE))
    if workers != [(str(i), "DesktopMarketPolicy", MODELS[selector]) for i in range(4)]:
        raise ValueError(f"Missing forecast worker identity: {workers}")
    if ("fell back" in transcript or "Traceback" in transcript
            or "Server shutdown completed." not in transcript):
        raise ValueError("A worker failed or the server did not reach shutdown")
    (journal_file,) = (output / "replays").glob("practice-*.jsonl")
    journal = journal_file.read_bytes()
    rows = [json.loads(line) for line in journal.splitlines()]
    start, finish = rows[0], rows[-1]
    if start["practice_opponent"] != selector or start["robots"] != [True] * 4:
        raise ValueError("Native roster differs from the requested selector")
    winner = finish.get("winner")
    if (finish["type"] != "finish" or type(winner) is not int or winner not in range(4)
            or finish["scores"][winner] < start["target"]):
        raise ValueError("Native referee did not record a winning score")
    traces = [json.loads(line.removeprefix("HAND_FORECAST_QUOTE ")) for line in transcript.splitlines()
              if line.startswith("HAND_FORECAST_QUOTE ")]
    if not traces or any(set(row) != {"observer", "turn", "particles", "invited", "supply", "resyncs"}
                         or row["observer"] not in range(4) or row["particles"] < 1 or row["particles"] > 256
                         or not row["invited"] or row["observer"] in row["invited"]
                         or not set(row["invited"]) <= set(range(4)) or not math.isfinite(row["supply"])
                         or not -1e-12 <= row["supply"] <= 1 + 1e-12 or row["resyncs"] < 0
                         for row in traces):
        raise ValueError("Missing or invalid per-quote posterior trace")
    uncertain = [r for r in traces if r["particles"] > 1 and 1e-8 < r["supply"] < 1-1e-8]
    if not uncertain:
        raise ValueError("No submitted offer had multiple joint hands and nontrivial supply odds")
    offers = [r for r in rows if r["type"] == "offer"]
    # Worker seats start at the first settlement, while the journal keeps native seat numbers.
    first = next(r["seat"] for r in rows if r["type"] == "build" and r["piece"] == "settlement")
    def public_key(row):
        return (row["turn"], row["seat"], tuple(i for i, invited in enumerate(row["to"]) if invited))
    def trace_key(row):
        return (row["turn"], (row["observer"] + first) % 4,
                tuple(sorted((seat + first) % 4 for seat in row["invited"])))
    public = Counter(map(public_key, offers))
    traced = Counter(map(trace_key, traces))
    uncertain_traces = Counter(map(trace_key, uncertain))
    # Repeated equal audiences can share a key. Only count uncertain forecasts
    # in excess of any worker proposals that never appeared in the public journal.
    matched_uncertain = sum(max(0, n - max(0, traced[key] - public[key]))
                            for key, n in uncertain_traces.items())
    if public - traced or not matched_uncertain:
        raise ValueError("Public offers do not confirm the traced worker forecasts")
    peak = max(Counter((r["turn"], r["seat"]) for r in offers).values())
    if peak > 3:
        raise ValueError("Offer budget exceeded")
    receipt = {
        "engine": "JSettlers2 2.6.10", "jar_sha256": JAR_SHA256, "selector": selector,
        "native_source_manifest_digest": frozen,
        "model": MODELS[selector], "native_seats_with_model": [int(s) for s, _, _ in workers],
        "worker_fallbacks": 0, "server_shutdown_completed": True, "target": start["target"],
        "native_winner": winner, "turns": finish["turn"], "final_scores": finish["scores"],
        "offers": len(offers), "settled_player_trades": sum(r["type"] == "trade" for r in rows),
        "maximum_offers_per_turn": peak, "multi_recipient_offers": sum(sum(r["to"]) > 1 for r in offers),
        "forecast_traces": len(traces), "uncertain_supply_traces": len(uncertain),
        "public_offers_with_matching_traces": len(offers),
        "verified_public_uncertain_offers_at_least": matched_uncertain,
        "quotes_by_canonical_seat": dict(sorted(Counter(r["observer"] for r in traces).items())),
        "uncertain_by_canonical_seat": dict(sorted(Counter(r["observer"] for r in uncertain).items())),
        "max_resyncs_by_canonical_seat": {
            seat: max(r["resyncs"] for r in traces if r["observer"] == seat)
            for seat in sorted({r["observer"] for r in traces})
        }, "journal_sha256": hashlib.sha256(journal).hexdigest()
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    (output / "public-replay.jsonl.gz").write_bytes(gzip.compress(journal, mtime=0))
    (output / "quote-traces.jsonl.gz").write_bytes(gzip.compress(
        ("\n".join(json.dumps(r, sort_keys=True) for r in traces) + "\n").encode(), mtime=0))
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh directory for server logs and verification artifacts")
    parser.add_argument("--selector", choices=MODELS, default="v9-hand-forecast")
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    run(args.output.resolve(), args.jar.resolve(), args.selector)
