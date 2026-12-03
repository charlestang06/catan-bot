"""Run matched games and checkpoint successful board-seat cases for safe resume."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
import gzip
import json
from pathlib import Path
from time import monotonic

import reference
from freeze import HERE, STUDY, PREVIOUS, NATIVE, digest
from trial import NAMED, Table, play, run_case

LOCK = HERE / "inference-lock.json"


def receipt():
    paths = [HERE/name for name in ("run.py", "trial.py", "freeze.py", "reference.py", "protocol.json",
                                     "boards.json", "prior-panel.json")]
    paths += [STUDY/name for name in ("candidate.py", "forecast.py", "candidate-development.json")]
    paths += [PREVIOUS/name for name in ("learned-choice.json", "learned_trade.py", "gameplay.py",
                                         "price-ablation/ranking.py", "tournament-spending/parameters.json")]
    paths += [NATIVE/"continuations.py"]
    return {"engine_and_v5": reference.BOARDS["baseline"],
            "files": {str(path.relative_to(reference.REPO)): digest(path) for path in paths}}


@lru_cache(maxsize=1)
def lock():
    current = receipt()
    if json.loads(LOCK.read_text()) != current:
        raise ValueError("sealed inference source differs")
    return digest(LOCK)


def modes(board):
    spec = reference.BOARDS["boards"][str(board)]
    names = [name for name in spec["arms"] if name != "v5"]
    if spec["panel"] == "smoke" or (spec["panel"] == "confirmation" and "terms" in names):
        names.append("prior")
    return names


def checkpoint(board, slot):
    return reference.OUT/"matched"/f"{board}-{slot['seat']}.json.gz"


def run_one(job):
    board, slot = job
    path = checkpoint(board, slot)
    stamp = lock()
    names = modes(board)
    if path.exists():
        row = reference.load(path)
        assert row["lock"] == stamp and row["board"] == board and row["seat"] == slot["seat"]
        assert set(row["arms"]) == set(names) | {"v5"}
        return
    v5 = reference.control(board, slot)
    # Cycle timing order deterministically to distribute shared-cache effects.
    offset = (board + slot["seat"]) % len(names)
    names = names[offset:] + names[:offset]
    row = run_case(board, slot, names, v5)
    row["lock"] = stamp
    reference.save(path, row)


def repack(panel):
    out = HERE/panel
    out.mkdir(exist_ok=True)
    temporary = out/"cases.tmp"
    with temporary.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=7,
                                                     mtime=0, filename="") as target:
        for board, slot in reference.jobs(panel):
            path = checkpoint(board, slot)
            with gzip.open(path, "rb") as source:
                target.write(source.read())
    temporary.replace(out/"cases.jsonl.gz")


def check_standalone(board, slot):
    # Fast reference loop for learned, then individual fully independent games
    # for every ranked arm. No prefix fork or table sharing across alternatives.
    reference.parent.BOARDS = reference.BOARDS
    original = reference.parent.game(board, slot, "learned")
    v5 = reference.control(board, slot)
    expected = reference.load(checkpoint(board, slot))["arms"]
    assert original["trace"] == expected["learned"]["trace"]
    for name in modes(board):
        t = Table(board, slot, [name])
        # Use the identical object to play, propose and respond, as in a deployed policy.
        t.ordinary[t.seat] = t.active[name]
        r = play(t, {}, v5, {})[name]
        for key in ("trace", "wins", "winner", "won", "turns", "offers", "eligible", "covered"):
            if key in r:
                assert json.loads(json.dumps(r[key])) == expected[name][key], (board, slot["seat"], name, key)
    return slot["seat"]


def run(args):
    if args.panel == "lock":
        raw = json.dumps(receipt(), indent=2) + "\n"
        if LOCK.exists() and LOCK.read_text() != raw:
            raise ValueError("lock differs; use a documented repair before proceeding")
        LOCK.write_text(raw)
        print(lock())
        return
    lock()
    jobs = reference.jobs(args.panel)
    if args.panel != "smoke":
        assert (HERE/"smoke"/"standalone-check.json").exists()
    if args.panel == "confirmation":
        assert (HERE/"pilot"/"cases.jsonl.gz").exists()
    t = monotonic()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pending = [pool.submit(run_one, job) for job in jobs]
        for completed, future in enumerate(as_completed(pending), 1):
            future.result()
            if completed % 32 == 0 or completed == len(pending):
                print(f"{args.panel} {completed}/{len(jobs)} assignments in {monotonic()-t:.1f}s", flush=True)
    repack(args.panel)
    if args.panel == "smoke":
        # First smoke seat is predetermined before any result is read.
        board, slot = jobs[0]
        check_standalone(board, slot)
        (HERE/"smoke"/"standalone-check.json").write_text(json.dumps({
            "board": board, "seat": slot["seat"], "arms": modes(board), "lock": lock(),
            "native_learned_trace_replicated": True, "all_standalone_traces_replicated": True,
        }, indent=2) + "\n")
        print("Excluded smoke paths reproduced independently.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("lock", "smoke", "pilot", "confirmation"))
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    run(parser.parse_args())
