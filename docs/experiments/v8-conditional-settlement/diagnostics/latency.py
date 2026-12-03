"""Reuse the prior paired timing workload on twenty old natural purchase menus."""

import argparse
import gzip
import json
import platform
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[1] / "v8-expansion-choice/latency/measure.py"
CANDIDATE = HERE.parent / "policy/candidate.py"
BASE = runpy.run_path(str(BENCH))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["measure", "score"])
    args = parser.parse_args()
    path = HERE / "latency-samples.json.gz"
    out = HERE / "latency-summary.json"
    if args.phase == "measure":
        hashes = {
            item: BASE["sha"](file)
            for item, file in (
                ("candidate", CANDIDATE),
                ("prior_benchmark", BENCH),
                ("protocol", HERE / "PROTOCOL.md"),
            )
        }
        cases = BASE["card_cases"](hashes)
        policy = runpy.run_path(str(CANDIDATE))["ConditionalCardPlanner"]
        rows = BASE["measure"](cases, policy)
        metadata = {
            "sources": hashes,
            "python": platform.python_version(),
            "machine": platform.machine(),
            "repetitions": BASE["ROUNDS"],
            "samples": {"card_or_settle": rows},
        }
        data = json.dumps(metadata, separators=(",", ":"), sort_keys=True).encode()
        path.write_bytes(gzip.compress(data, mtime=0))
    timings = BASE["timings"](json.loads(gzip.decompress(path.read_bytes()))["samples"])
    if args.phase == "measure":
        out.write_text(json.dumps(timings, indent=2) + "\n")
    else:
        assert json.loads(out.read_bytes()) == timings
    print(json.dumps(timings))


if __name__ == "__main__":
    main()
