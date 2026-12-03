"""Run the exploratory affordability-conditioned scorer on frozen matched assignments."""

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gameplay"))
import reference
import trial
from ranker import AffordableRanker


def fingerprint():
    files = [HERE / name for name in ("protocol.json", "ranker.py", "run.py")]
    files.append(HERE.parent / "gameplay/inference-lock.json")
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def assignments(panel):
    jobs = reference.jobs(panel)
    if panel == "confirmation":
        jobs = [(b, slot) for b, slot in jobs if 198966000 <= b <= 198966063]
    assert len(jobs) == (4 if panel == "smoke" else 256)
    return jobs


def simulate(job):
    board, slot = job
    stamp = fingerprint()
    assert stamp == json.loads((HERE / "lock.json").read_text())
    path = reference.OUT / "affordable" / f"{board}-{slot['seat']}.json.gz"
    if path.exists():
        row = reference.load(path)
        assert row["source"] == stamp and (row["board"], row["seat"]) == (board, slot["seat"])
        return row
    v5 = reference.control(board, slot)
    table = trial.Table(board, slot, ["full"])
    policy = table.active["full"]
    policy.ranker = ranker = AffordableRanker(policy.forecast_tracker)
    first_v5 = {}
    r = trial.play(table, {}, v5, first_v5)["full"]
    common = min(len(r["rolls"]), len(v5["rolls"]))
    assert common > 0 and v5["rolls"][:common] == [list(x) for x in r["rolls"][:common]]
    assert r["setup"] == v5["setup"]
    if not first_v5:
        assert r["trace"] == v5["trace"] and r["winner"] == v5["winner"]
    row = dict(source=stamp, board=board, chance=slot["chance"], seat=slot["seat"], clockwise=slot["clockwise"],
               layout=reference.BOARDS["boards"][str(board)]["layout"], setup=r["setup"],
               checked_rolls=common, deviations_vs_original=ranker.differences,
               arm={k:r[k] for k in ("eligible","covered","trace","turns","won","winner","offers","latencies")})
    reference.save(path, row)
    return row


def persist(panel, workers):
    if panel == "confirmation" and not (HERE / "smoke.jsonl.gz").is_file():
        raise ValueError("run the excluded smoke panel first")
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(simulate, job) for job in assignments(panel)]
        for future in as_completed(futures):
            rows.append(future.result())
            if len(rows) % 32 == 0:
                print(f"{panel} {len(rows)} assignments complete", flush=True)
    reference.parent.write_gz(HERE / f"{panel}.jsonl.gz", sorted(rows, key=lambda r: (r["board"],r["seat"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("lock", "smoke", "confirmation"))
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.panel == "lock":
        path = HERE / "lock.json"
        stamp = json.dumps(fingerprint(), indent=2) + "\n"
        if path.exists() and path.read_text() != stamp:
            raise ValueError("existing follow-up lock differs")
        path.write_text(stamp)
    else:
        persist(args.panel, args.workers)
