"""Play two fresh send/pass futures per sampled offer on independent boards."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent / "model"
sys.path.insert(0, str(MODEL))
import collect
from continuations import encode, write_file


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_inputs():
    boards = json.loads((HERE / "boards.json").read_bytes())
    development = json.loads((MODEL / "boards.json").read_bytes())
    for name, expected in development["sources"].items():
        assert digest(HERE.parents[1] / name) == expected, name
    assert development["engine_and_v5"] == boards["identity"]
    assert (
        digest(MODEL / "development.jsonl.gz")
        == json.loads((MODEL / "coefficients.json").read_bytes())["development_sha256"]
    )
    assert digest(HERE.parent / "protocol.json") == boards["protocol_sha256"]
    jobs = [
        collect.make_job(row["board"], row["seat"], boards["tapes"]) for row in boards["boards"]
    ]
    assert all(
        job["layout"] == row["layout"] for job, row in zip(jobs, boards["boards"], strict=True)
    )
    return {
        "inputs": {
            name: digest(path)
            for name, path in {
                "holdout_boards": HERE / "boards.json",
                "training_boards": MODEL / "boards.json",
                "coefficients": MODEL / "coefficients.json",
                "holdout_driver": Path(__file__),
                "scoring": HERE / "score.py",
            }.items()
        },
        "jobs": jobs,
    }


def main(workers):
    selected = freeze_inputs()
    path = HERE / "inference-lock.json"
    raw = encode(selected) + b"\n"
    if path.exists() and path.read_bytes() != raw:
        raise ValueError("independent study sources or assigned slots changed")
    write_file(path, raw)
    stamp = digest(path)
    with ProcessPoolExecutor(workers) as executor:
        rows = list(executor.map(collect.run_job, [(job, stamp) for job in selected["jobs"]]))
    assert [r["job"] for r in rows] == selected["jobs"]
    write_file(
        HERE / "cases.jsonl.gz",
        gzip.compress(b"".join(encode(r) + b"\n" for r in rows), compresslevel=9, mtime=0),
    )
    print(f"Completed {len(rows)} independent board assignments.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=2)
    main(parser.parse_args().workers)
