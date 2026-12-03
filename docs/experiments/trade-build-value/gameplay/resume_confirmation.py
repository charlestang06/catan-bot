"""Share workers with an already-running blind v5 reference job.

Each submission owns one board-seat checkpoint. Only the number of pending
submissions changes as the standalone v5 workers finish; inference and the
sealed panel are delegated to the pinned run_one implementation.
"""
import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from time import monotonic, sleep

import reference
from run import HERE, lock, repack, run_one


def run(workers):
    lock()
    while not (HERE / "pilot/cases.jsonl.gz").exists():
        sleep(20)
    assert (HERE / "smoke/standalone-check.json").exists()
    jobs = reference.jobs("confirmation")
    total = len(jobs)
    submitted = 0
    completed = 0
    futures = set()
    start = monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        while completed < total:
            controls = len(list((reference.OUT/"control").glob("198966*.json.gz")))
            capacity = workers if controls == total else 1
            while len(futures) < capacity and submitted < total:
                board, slot = jobs[submitted]
                path = reference.OUT/"control"/f"{board}-{slot['seat']}.json.gz"
                if not path.exists():
                    break
                futures.add(pool.submit(run_one, (board, slot)))
                submitted += 1
            if not futures:
                sleep(10)
                continue
            done, futures = wait(futures, timeout=10, return_when=FIRST_COMPLETED)
            for finished in done:
                finished.result()
                completed += 1
                if completed % 64 == 0 or completed == total:
                    print(f"{completed}/{total} complete in {monotonic()-start:.1f}s; {capacity} matched workers", flush=True)
    repack("confirmation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1,9), default=7)
    run(parser.parse_args().workers)
