"""Reusable v5 control games, independent of the new inference source or outcomes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import sys

from freeze import HERE, PREVIOUS, REPO, digest
sys.path.insert(0, str(PREVIOUS))
import gameplay as parent
from continuations import identity

BOARDS = json.loads((HERE/"boards.json").read_text())
PLAN = json.loads((HERE/"prior-panel.json").read_text())
assert digest(HERE/"boards.json") == PLAN["board_manifest_sha256"]
assert BOARDS["protocol_sha256"] == digest(HERE/"protocol.json")
OUT = REPO / "runs/trade-build-value"
SOURCE = {"source": digest(Path(__file__)), "parent": digest(PREVIOUS/"gameplay.py"),
          "boards": digest(HERE/"boards.json"), "baseline": BOARDS["baseline"]}


def jobs(panel):
    return [(int(board), slot) for board, spec in BOARDS["boards"].items()
            if spec["panel"] == panel for slot in spec["slots"]]


def save(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    parent.write_gz(path, [record])


def load(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def control(board, slot):
    path = OUT/"control"/f"{board}-{slot['seat']}.json.gz"
    if path.exists():
        row = load(path)
        assert row["source"] == SOURCE and row["board"] == board and row["slot"] == slot
        return row["run"]
    assert identity() == BOARDS["baseline"]
    parent.BOARDS = BOARDS
    result = parent.game(board, slot, "baseline")
    # Run canonicalisation also gives identical data types on write or resume.
    result = json.loads(json.dumps(result))
    save(path, {"board": board, "slot": slot, "run": result, "source": SOURCE})
    return result


def work(job):
    control(*job)
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=("smoke", "pilot", "confirmation"))
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    panel = jobs(args.panel)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, _ in enumerate(pool.map(work, panel), 1):
            if i % 200 == 0 or i == len(panel):
                print(f"{i}/{len(panel)} reference games saved without reporting outcomes", flush=True)
