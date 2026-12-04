"""Collect a fresh panel without changing initial project nomination or native opponents."""

import argparse
import gzip
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "forecast"))
from actions import play
from capture import ARENA, PANEL, _configure_worker, _single_thread_environment, game
from predictions import records


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    path = HERE / "assignments.json"
    digest = hashlib.sha256((HERE.parent / "forecast/capture.py").read_bytes()).hexdigest()
    if a.mode == "lock":
        assert not path.exists()
        slots = PANEL["schedule"](811388, 64)
        old = json.loads((HERE.parent / "forecast/assignments.json").read_bytes())["schedules"]
        assert not {s["layout"] for s in slots} & {
            s["layout"] for group in old.values() for s in group
        }
        path.write_text(json.dumps({"collector": digest, "schedule": slots}, indent=2) + "\n")
        return
    manifest = json.loads(path.read_bytes())
    assert manifest["collector"] == digest
    slots = manifest["schedule"]
    out = HERE / "fresh.jsonl.gz"
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            lines = []
            for i, r in enumerate(pool.map(game, slots), 1):
                lines.append(ARENA["encode"](r) + b"\n")
                if i % 8 == 0:
                    print(i, len(slots), flush=True)
        out.write_bytes(gzip.compress(b"".join(lines), mtime=0))
    data = records(out)
    for r, s in zip(data, slots, strict=True):
        assert all(r[k] == v for k, v in s.items())
        assert len({p["site"] for p in r["projects"]}) == len(r["projects"])
    if a.mode == "replay":
        for i in range(2):
            orig = play(slots[i])
            assert orig["trace"] == data[i]["native"]["trace"]
    print("Fresh projects", sum(len(r["projects"]) for r in data), flush=True)


if __name__ == "__main__":
    main()
