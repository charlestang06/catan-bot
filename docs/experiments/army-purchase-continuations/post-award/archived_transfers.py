"""Separate follow-up on every focal takeover in the previous stock arena."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import forks
import roots

HERE = roots.HERE
PRIOR = roots.STUDIES / "largest-army-race/arena"


def assignments():
    games = roots.data(PRIOR / "games.jsonl.gz")
    slots = json.loads((PRIOR / "schedule.json").read_bytes())["schedule"]
    samples = []
    for row, s in zip(games, slots, strict=True):
        assert row["board"] == s["board"] and row["seat"] == s["seat"]
        awards = row["stock"]["army_transfers"]
        focal = next((j for j, a in enumerate(awards) if a[2] == s["seat"]), None)
        if focal:
            samples.append({"slot": s, "turn": awards[focal][1], "former": awards[focal - 1][2]})
    return {
        "stock_games": len(games),
        "sample": samples,
        "hashes": {
            str(p.relative_to(roots.STUDIES)): roots.sha(p.read_bytes())
            for p in (
                HERE / "archived_transfers.py",
                HERE / "fork-lock.json",
                PRIOR / "games.jsonl.gz",
                PRIOR / "schedule.json",
            )
        },
    }


def capture(entry):
    r, _ = roots.capture(entry["slot"])
    assert r["award"]["turn"] == entry["turn"] and r["award"]["previous"] == entry["former"]
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("lock", "screen", "run", "verify"))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    receipt = HERE / "archived-transfer-lock.json"
    if args.phase == "lock":
        assert not receipt.exists()
        roots.dump(receipt, assignments())
        return
    lock = json.loads(receipt.read_bytes())
    assert (
        lock == assignments()
        and json.loads((HERE / "fork-lock.json").read_bytes()) == forks.bindings()
    )
    sample = lock["sample"]
    path = HERE / "archived-transfer-roots.jsonl.gz"
    if args.phase == "screen":
        with (
            forks._single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=forks._configure_worker) as pool,
        ):
            roots.save(path, list(pool.map(capture, sample)))
        return
    data = roots.data(path)
    tasks = [(e["slot"], r) for e, r in zip(sample, data, strict=True) if "observation" in r]
    a, b = (HERE / f"archived-transfer-{n}.jsonl.gz" for n in ("native", "public"))
    if args.phase == "run":
        with (
            forks._single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=forks._configure_worker) as pool,
        ):
            public = list(pool.map(forks.public, tasks))
            roots.save(b, public)
            roots.save(a, list(pool.map(forks.trials, tasks)))
    ns, qs = roots.data(a), roots.data(b)
    group = []
    for (_, r), n, q in zip(tasks, ns, qs, strict=True):
        assert r["board"] == n["board"] == q["board"] and len(n["futures"]) == 12
        for f in n["futures"]:
            forks.matched({k: f[k] for k in forks.plans.PLANS})
            assert all(f[k]["points"][f[k]["winner"]] >= 10 for k in forks.plans.PLANS)
        group.append((r, n, q["quote"]))
    result = {
        "scheduled_old_boards": lock["stock_games"],
        "focal_first_took_from_a_holder": len(sample),
        "eligible": len(group),
        "estimates": forks.describe(group),
        "cases": [
            {
                "board": r["board"],
                "seat": r["seat"],
                "award": r["award"],
                "targets": r["targets"],
                "choice": q["plan"],
                "wins": {
                    k: sum(f[k]["winner"] == r["seat"] for f in n["futures"])
                    for k in forks.plans.PLANS
                },
            }
            for r, n, q in group
        ],
    }
    dst = HERE / "archived-transfer-summary.json"
    if args.phase == "run":
        roots.dump(dst, result)
    else:
        assert result == json.loads(dst.read_bytes())
    print(result, flush=True)


if __name__ == "__main__":
    main()
