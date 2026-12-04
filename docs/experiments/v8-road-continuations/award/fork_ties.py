"""Play both tied improving edges from the sole improving tie in the first 48 boards."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

from run import HERE, base

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def roots():
    records = base.read_rows(HERE / "screen-games.jsonl.gz")
    tied = []
    for row in records:
        for m in row["menus"]:
            options = m.get("continuations", [])
            if not options:
                continue
            top = max(o["value"] for o in options)
            stock = next(o for o in options if o["edge"] == m["stock"])
            choices = [o for o in options if abs(o["value"] - top) < 1e-10]
            if len(choices) > 1 and top - stock["value"] >= 0.05:
                tied.append((row, m, choices))
    assert len(tied) == 1 and tied[0][0]["board"] == 811350025
    return tied


def compare(task):
    slot, menu, chosen, future = task
    version = menu["version"]
    seed = base.ARENA["_key"](slot["board"], 811359, future) if future else None
    row = base.compare(
        (
            slot,
            (version, seed) if seed is not None else None,
            (version, chosen["edge"], chosen["projected_settlement"]),
        )
    )
    return {
        "board": slot["board"],
        "seat": slot["seat"],
        "root_version": version,
        "root_turn": menu["turn"],
        "ordinary_edge": menu["stock"],
        "chosen_edge": chosen["edge"],
        "projected_site": chosen["projected_settlement"],
        "future": future,
        "seed": seed,
        "deck": row["deck"],
        "stock": row["stock"],
        "alternative": row["roads"],
        "stock_receipt": row["stock_outcome"],
        "alternative_receipt": row["roads_outcome"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    [(row, menu, choices)] = roots()
    tasks = [
        ({k: row[k] for k in base.SLOT}, menu, candidate, j)
        for candidate in choices
        for j in range(3)
    ]
    path = HERE / "tie-forks.json"
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            branches = list(pool.map(compare, tasks))
        base.dump(path, {"stock_root": menu, "branches": branches})
    data = json.loads(path.read_bytes())
    assert data["stock_root"] == menu and len(data["branches"]) == len(tasks)
    for j in range(3):
        group = [r for r in data["branches"] if r["future"] == j]
        assert {r["chosen_edge"] for r in group} == {r["edge"] for r in choices}
        assert len({r["deck"] for r in group}) == 1
        assert all(r["stock"] == group[0]["stock"] for r in group)
        if j == 0:
            assert group[0]["stock"] == row["stock"]
    if a.mode == "replay":
        assert base.encode(compare(tasks[0])) == base.encode(data["branches"][0])
    print(
        [
            (
                r["chosen_edge"],
                r["future"],
                r["stock"]["winner"] == r["seat"],
                r["alternative"]["winner"] == r["seat"],
            )
            for r in data["branches"]
        ],
        flush=True,
    )


if __name__ == "__main__":
    main()
