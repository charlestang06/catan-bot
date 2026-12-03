"""Use spare workers after concurrent blind baselines finish, with the same frozen jobs."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

from games import CACHE, assignments, identity_lock, model_digest, run_one


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,choices=range(1,9),default=4)
    parser.add_argument("--during-controls",type=int,choices=range(1,9),default=2)
    args=parser.parse_args()
    assert args.during_controls<=args.workers
    jobs=assignments("confirmation")
    stamp=identity_lock() | model_digest()
    expected=[CACHE/n/f"{b}-{slot['seat']}.json.gz" for n in ("v5","learned") for b,_,slot in jobs]
    pending=set()
    started=completed=0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        while completed<len(jobs):
            available=args.workers if all(path.exists() for path in expected) else args.during_controls
            while started<len(jobs) and len(pending)<available:
                pending.add(pool.submit(run_one,(*jobs[started],"gate",stamp)))
                started+=1
            done,pending=wait(pending,return_when=FIRST_COMPLETED)
            for future in done:
                future.result()
                completed+=1
                if completed%64==0 or completed==len(jobs):
                    print(completed,len(jobs),"gate games;",available,"workers",flush=True)


if __name__=="__main__":
    main()
