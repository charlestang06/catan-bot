"""Time exact-offer decisions on an audited Colonist position."""
import argparse
import json
import math
import runpy
import subprocess
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryFile
from time import perf_counter


def exchanges(replay, decision):
    requests = []
    worker = None
    with replay.open() as rows:
        for line in rows:
            row = json.loads(line)
            if row["kind"] != "native_request":
                continue
            message = row["payload"]
            if worker is None:
                if message["type"] != "before":
                    continue
                worker = row["worker"]
            if row["worker"] != worker:
                continue
            requests.append(message)
            if message.get("n") == decision:
                if not message.get("trades", {}).get("offer"):
                    raise ValueError(f"decision {decision} has no offer opportunity")
                return requests
    raise ValueError(f"native decision {decision} is missing")


def benchmark(player, requests, repetitions, visits):
    launch = runpy.run_path(str(player / "run.py"))["launch"]
    cmd, env = launch(player, visits, None)
    target = requests[-1]
    samples = {mode: [] for mode in ("native", "exact_terms", "compare_builds")}
    choices = {mode: Counter() for mode in samples}
    with TemporaryFile(mode="w+") as errors, subprocess.Popen(
        cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True
    ) as worker:
        def request(message, expect):
            start = perf_counter()
            worker.stdin.write(json.dumps(message) + "\n")
            worker.stdin.flush()
            line = worker.stdout.readline()
            elapsed_ms = (perf_counter() - start) * 1000
            if not line:
                errors.seek(0)
                raise RuntimeError(errors.read())
            result = json.loads(line)
            if result.get("type") != expect:
                raise RuntimeError(result)
            return result, elapsed_ms

        for repeat in range(repetitions + 1):
            for mode, times in samples.items():
                for message in requests[:-1]:
                    request(message, "ready" if message["type"] == "before" else "decide")
                offer = {**target["trades"]["offer"], "exact_two_card_terms": mode != "native",
                         "compare_builds": mode == "compare_builds"}
                reply, elapsed = request({**target, "trades": {**target["trades"], "offer": offer}}, "decide")
                if reply["n"] != target["n"]:
                    raise ValueError(f"unexpected reply sequence: {reply}")
                action = reply["action"]
                if mode != "native" and action[0] == "offer" and any(
                    sum(action[1][direction].values()) > 2 for direction in ("give", "get")
                ):
                    raise ValueError(f"worker exceeded the exact offer limit: {action}")
                if repeat:
                    times.append(elapsed)
                    choices[mode][json.dumps(action, sort_keys=True)] += 1
                worker.stdin.write(json.dumps({"type": "after", "game_id": target["game_id"], "winner": None}) + "\n")
                worker.stdin.flush()
        worker.stdin.close()
        if worker.wait(timeout=5):
            errors.seek(0)
            raise RuntimeError(errors.read())
    return {
        mode: {
            "median_ms": round(median(times), 2),
            "p95_ms": round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 2),
            "choices": [{"action": json.loads(action), "count": count} for action, count in choices[mode].items()],
        }
        for mode, times in samples.items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("decision", type=int)
    parser.add_argument("--repeat", type=int, default=20)
    parser.add_argument("--visits", type=int, choices=(256, 512), default=256)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    requests = exchanges(args.replay, args.decision)
    print(json.dumps(benchmark(args.player.resolve(), requests, args.repeat, args.visits), indent=2))


if __name__ == "__main__":
    main()
