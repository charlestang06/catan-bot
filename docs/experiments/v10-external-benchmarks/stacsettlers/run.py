"""Run frozen four-player lineups through the StacSettlers Open Seat simulation."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def atomic_json(path, content):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(content, sort_keys=True) + "\n")
    temporary.replace(path)


def run_fixture(root, bridge, manifest, type_pdf, seed, lineup):
    directory = root / str(seed) / lineup
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / "result.json"
    protocol = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if output.exists():
        existing = json.loads(output.read_text())
        if existing["manifest_sha256"] != protocol:
            raise ValueError(f"Manifest changed for {directory}")
        return existing
    for subdir in ("records", "agents", "receipts"):
        (directory / subdir).mkdir(exist_ok=True)
    flags = manifest["pomcp"]["flags"]
    agents = [(1, f"{bot}{seat}", "osp") if bot == "V" else (1, f"{bot}{seat}", "mcts", flags)
              for seat, bot in enumerate(lineup)]
    config = bridge.config(f"v10stac{seed}{lineup}", 1, agents, chat=True, trades=True)
    config = "NoShuffle=true\nPlayerToStart=0\n" + config
    # The Java bridge takes the child command as a blank-separated string.
    child = f"{sys.executable} {Path(__file__).with_name('stac_v10.py')}"
    properties = {"bench.seed": seed, "bench.max_steps": manifest["max_steps"],
                  "osp.trade_in_chat": "true", "osp.max_failed_games": 0,
                  "osp.log": directory / "agents", "osp.record": directory / "records"}
    arguments = ["java", "-Xmx1536m", "-XX:ActiveProcessorCount=4",
                 f"-Dosp.agent={child}", *(f"-D{k}={v}" for k, v in properties.items()),
                 "-cp", bridge.classpath(), "osp.stacsettlers.OSPSimulation", "config.txt"]
    (directory / "config.txt").write_text(config)
    (directory / bridge.TYPE_PDF).write_bytes(type_pdf.read_bytes())
    environment = {**os.environ, "COLONIST_OSP_RECEIPTS": str(directory / "receipts")}
    timed_out = False
    with (directory / "simulation.log").open("w") as log:
        try:
            completed = subprocess.run(arguments, cwd=directory, stdout=log, stderr=subprocess.STDOUT,
                                       env=environment, timeout=manifest["max_game_seconds"], check=False)
            status = completed.returncode
        except subprocess.TimeoutExpired:
            status = None
            timed_out = True
    result = {"seed": seed, "lineup": lineup, "winner": None, "manifest_sha256": protocol,
              "status": status, "timed_out": timed_out}
    text = (directory / "simulation.log").read_text(errors="replace")
    finals = [json.loads(line[line.index("{"):]) for line in text.splitlines() if '"type":"osp-result"' in line]
    traces = sorted((directory / "records").glob("*.jsonl"))
    trace = []
    if traces:
        trace = [json.loads(line) for line in traces[-1].read_text().splitlines() if line.endswith("}")]
    if trace:
        before = trace[0]
        assert before["stacsettlers_first"] == 0
        assert "".join(name[0] for name in before["names"]) == lineup, before["names"]
        result["board_sha256"] = hashlib.sha256(json.dumps(before["board"], sort_keys=True).encode()).hexdigest()
        result["steps"] = sum(row["type"] == "step" for row in trace)
        result["gaps"] = trace[-1].get("gaps")
    latency = [[] for _ in lineup]
    trading = [Counter() for _ in lineup]
    for seat, elapsed in re.findall(r"bench-search ([0-3]) (\d+)", text):
        latency[int(seat)].append(int(elapsed) // 1000)
    for seat, kind in re.findall(r"bench-trade ([0-3]) (offer|counter)", text):
        trading[int(seat)][kind + "s"] += 1
    offerer = None
    for row in trace:
        if row["type"] != "step":
            continue
        kind = row["action"][0]
        seat = row["seat"]
        if kind == "offer":
            offerer = seat
        elif kind == "respond" and row["action"][1]["accept"]:
            assert offerer is not None
            trading[offerer]["outgoing_deals"] += 1
            trading[seat]["incoming_deals"] += 1
            offerer = None
        elif kind == "bank_trade":
            trading[seat]["bank_trades"] += 1
    for receipt_file in (directory / "receipts").glob("*.json"):
        receipt = json.loads(receipt_file.read_text())
        latency[receipt["seat"]] = [round(t * 1000) for t in receipt["decision_ms"]]
    result["trading"] = list(map(dict, trading))
    result["latency"] = [latency_stats(values) for values in latency]
    if len(finals) == 1:
        final = finals[0]
        assert "".join(name[0] for name in final["players"]) == lineup, final["players"]
        seats = final["result"]["seats"]
        failures = [s for s in seats if s["failures"] or s["fallbacks"] or s["stalls"]]
        result.update(vp=final["vp"], turns=final["result"]["turns"], failures=failures,
                      referee_winner=final["winner"], seats=seats)
        if status == 0 and not failures and trace and trace[-1].get("winner") == final["winner"]:
            result["winner"] = final["winner"]
    atomic_json(output, result)
    return result


def latency_stats(values):
    values = sorted(values)
    count = len(values)
    return {"count": count, "sum_us": sum(values),
            "p95_us": values[(95 * count + 99) // 100 - 1] if count else None,
            "max_us": values[-1] if count else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--bridge", type=Path, required=True)
    parser.add_argument("--type-pdf", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    root = args.out.resolve()
    input_data = json.loads(args.manifest.read_text())
    if os.environ.get("PYTHONHASHSEED") != "917406":
        parser.error("set PYTHONHASHSEED=917406")
    inputs = {Path(__file__).with_name(name): digest for name, digest in input_data["source_sha256"].items()}
    inputs[args.type_pdf] = input_data["pomcp"]["type_pdf_sha256"]
    inputs[Path(os.environ["STACSETTLERS_JAR"])] = input_data["jar_sha256"]
    for path, digest in inputs.items():
        if sha256(path) != digest:
            parser.error(f"SHA-256 mismatch for {path}")
    sys.path.insert(0, str(args.bridge.resolve()))
    import stacsettlers as bridge

    jobs = [(seed, lineup) for seed in input_data["boards"] for lineup in input_data["lineups"]]
    with ThreadPoolExecutor(args.workers) as executor:
        futures = [executor.submit(run_fixture, root, bridge, input_data, args.type_pdf, seed, lineup) for seed, lineup in jobs]
        for future in futures:
            row = future.result()
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
