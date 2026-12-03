"""Revisit the first two changed boards under two new native continuations per root."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from experiment import ARENA, ARMS, HERE, Monitor, compact, game, read_rows

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def jobs(rows):
    examples = []
    for row in rows:
        roots = {a: row["arms"][a]["root"] for a in ARMS if row["arms"][a]["root"]}
        if not roots:
            continue
        earliest = min(r["version"] for r in roots.values())
        roots = {a: t for a, t in roots.items() if t["version"] == earliest}
        slot = {k: row[k] for k in ("board", "field", "seat", "chance", "layout")}
        examples.append((slot, roots))
        if len(examples) == 2:
            break
    return [(slot, roots, i) for slot, roots in examples for i in (0, 1)]


def play(job):
    slot, roots, i = job
    root = next(iter(roots.values()))
    version = root["version"]
    key = ARENA["_key"](811322, slot["chance"], i)
    run = ARENA["run_game"]
    old = run.__globals__["ChanceTape"]

    class Future(old):
        def step(self, driver, view, action):
            if view.context.version >= version:
                self.seed = key
            return super().step(driver, view, action)

    with patch.dict(run.__globals__, {"ChanceTape": Future}):
        stock, events = game(slot, Monitor(()))
        prefix = [e for e in events if e[0] < version]
        stock_at_root = next(e[4] for e in events if e[0] == version and e[3] == "act")
        assert all(stock_at_root[k] == v for k, v in root["stock"]["decision"].items())
        seen = {}
        arms = {}
        for a, r in roots.items():
            action = r["selected"]["decision"]
            move = (action["target"], action["partner"])
            if move not in seen:
                replay = Monitor((), replay=r)
                new, changed = game(slot, replay)
                assert replay.visited and [e for e in changed if e[0] < version] == prefix
                assert all(x == y for x, y in zip(stock["rolls"], new["rolls"]))
                assert stock["deck"] == new["deck"]
                seen[move] = compact(new)
            arms[a] = {"decision": action, **seen[move]}
    return {
        **slot,
        "root": version,
        "repeat": i,
        "post_decision_chance": key,
        "prefix_sha256": ARENA["sha"](ARENA["encode"](prefix)),
        "stock": compact(stock),
        "arms": arms,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("run", "check", "replay"))
    p.add_argument("--workers", default=2, type=int)
    args = p.parse_args()
    path = HERE / "fresh-forks.json"
    chosen = jobs(read_rows(HERE / "screen-games.jsonl.gz"))
    if args.action == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(play, chosen))
    else:
        rows = json.loads(path.read_bytes())["futures"]
    scores = {a: Counter() for a in ARMS}
    for (slot, roots, i), r in zip(chosen, rows, strict=True):
        assert r["repeat"] == i and r["board"] == slot["board"] and set(r["arms"]) == set(roots)
        for a, after in r["arms"].items():
            old = r["stock"]["winner"] == r["seat"]
            new = after["winner"] == r["seat"]
            scores[a].update(
                {
                    "pairs": 1,
                    "stock_wins": old,
                    "wins": new,
                    "gains": new and not old,
                    "losses": old and not new,
                }
            )
    result = {"futures": rows, "counts": scores}
    if args.action == "run":
        ARENA["dump"](path, result)
    else:
        assert ARENA["encode"](result) == ARENA["encode"](json.loads(path.read_bytes()))
    if args.action == "replay" and chosen:
        assert ARENA["encode"](play(chosen[0])) == ARENA["encode"](rows[0])
    print(scores)


if __name__ == "__main__":
    main()
