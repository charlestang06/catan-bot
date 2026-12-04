"""Replay the two original award roads with matched new chance and remembered destinations."""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import ARENA, BASE, HERE, SLOT, first_arrival

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

ARMS = {"stock": 7, "site_edge": 39, "site_and_memory": 39}


class Forced(PlannerPolicy):
    def __init__(self, name, v):
        super().__init__()
        self.name, self.version = name, v
        self.stats, self.decisions = Counter(), []
        self.decision = None

    def act(self, view):
        action = super().act(view)
        if view.context.version != self.version:
            return action
        assert action.kind == "BUILD_ROAD" and action.target == 7
        chosen = next(
            a for a in view.legal_actions if a.kind == action.kind and a.target == ARMS[self.name]
        )
        tracker = self.destination_plan
        self.decision = {
            "stock": action.target,
            "before_target": tracker.target,
            "before_route": list(tracker.route),
        }
        if self.name == "site_and_memory":
            previous = tracker.target
            tracker.target, tracker.route, tracker.source = 31, (chosen.target,), "expansion"
            tracker._alternate = None
            tracker._last_view = view
            tracker._record(action, chosen, previous, "race_to_destination")
        self.decision.update(
            chosen=chosen.target, after_target=tracker.target, after_route=list(tracker.route)
        )
        return chosen


def original():
    return next(
        r
        for r in BASE["read_rows"](
            HERE.parents[1] / "v8-road-continuations/search/screen-games.jsonl.gz"
        )
        if r["board"] == 811361011
    )


def semantic(ev):
    details = {k: v for k, v in ev[4].items() if k != "offer_id"}
    return [ev[1], ev[2], ev[3], details]


def first_rival(left, right, version, seat):
    a, b = (
        [semantic(e) for e in events if e[0] > version and e[2] != seat] for events in (left, right)
    )
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return {"same_prior_rival_events": i, "stock": x, "alternative": y}
    return None


def run(index):
    old = original()
    slot = {k: old[k] for k in SLOT}
    v = old["root"]["version"]
    seed = ARENA["_key"](811381, slot["board"], index) if index else None
    suffix = (v, seed) if index else None
    board = ARENA["corrected_game"]().reset(slot["board"]).board
    branches = {}
    starts = {}
    for arm in ARMS:
        policy = Forced(arm, v)
        raw, actions, builds = BASE["game"](slot, policy, suffix)
        assert policy.decision is not None
        starts[arm] = (raw, actions)
        first = next(b for b in builds if b["version"] == v)
        assert (
            first["holder"] == slot["seat"]
            and first["focal_points"] == 6
            and first["focal_trail"] == 5
        )
        branches[arm] = {
            "decision": policy.decision,
            "race": first_arrival(slot, builds, old["root"], 31, board, raw["turn"]),
            "finish": BASE["result"](raw),
        }
    stock, sa = starts["stock"]
    diffs = {}
    for arm in ("site_edge", "site_and_memory"):
        comp, ca = starts[arm]
        assert stock["deck"] == comp["deck"] and all(
            a == b for a, b in zip(stock["rolls"], comp["rolls"])
        )
        i = next(i for i, (a, b) in enumerate(zip(sa, ca)) if a != b)
        assert sa[i][:4] == ca[i][:4] == [v, 43, slot["seat"], "act"]
        assert sa[i][4]["target"] == 7 and ca[i][4]["target"] == 39
        if index == 0:
            diffs[arm] = first_rival(sa, ca, v, slot["seat"])
    if index == 0:
        assert (
            branches["stock"]["finish"] == old["stock"]
            and branches["site_edge"]["finish"] == old["roads"]
        )
    return {
        "index": index,
        "chance_after_root": seed,
        "deck": stock["deck"],
        "branches": branches,
        "original_rival_divergences": diffs,
    }


def summarize(rows, seat):
    return {
        arm: {
            "focal_wins": sum(r["branches"][arm]["finish"]["winner"] == seat for r in rows),
            "by_eight": dict(Counter(r["branches"][arm]["race"]["by_eight"] for r in rows)),
            "by_finish": dict(Counter(r["branches"][arm]["race"]["label"] for r in rows)),
            "seat3_vertex32_by_eight": sum(
                (b := r["branches"][arm]["race"])["actor"] == 3
                and b["vertex"] == 32
                and b["by_eight"] != "open"
                for r in rows
            ),
        }
        for arm in ARMS
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    lock = HERE / "anchor-freeze.json"
    expected = {
        "revision": "63b5c19e",
        "source_sha256": {
            f.name: BASE["sha"](f.read_bytes())
            for f in (Path(__file__), HERE / "ANCHOR-FUTURES.md", HERE / "freeze.json")
        },
        "board": 811361011,
        "version": 166,
        "domain": 811381,
        "new_indices": list(range(1, 7)),
    }
    if a.mode == "lock":
        assert not lock.exists()
        BASE["dump"](lock, expected)
        return
    assert json.loads(lock.read_bytes()) == expected
    path = HERE / "anchor-futures.json"
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(run, range(7)):
                rows.append(row)
                print("Finished future", row["index"], flush=True)
        BASE["dump"](
            path,
            {
                "board": 811361011,
                "seat": 1,
                "new": summarize(rows[1:], 1),
                "original": summarize(rows[:1], 1),
                "rows": rows,
                "lock_sha256": BASE["sha"](lock.read_bytes()),
            },
        )
    results = json.loads(path.read_bytes())
    assert [r["index"] for r in results["rows"]] == list(range(7))
    assert len({r["chance_after_root"] for r in results["rows"]}) == 7
    assert results["new"] == summarize(results["rows"][1:], 1)
    assert results["original"] == summarize(results["rows"][:1], 1)
    if a.mode == "replay":
        assert BASE["encode"](run(1)) == BASE["encode"](results["rows"][1])
    print(results["new"])


if __name__ == "__main__":
    main()
