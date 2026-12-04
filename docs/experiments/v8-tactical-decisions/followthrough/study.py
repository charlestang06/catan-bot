"""Transfer the settlement target to ordinary v8 after an award-edge intervention."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROADS = HERE.parent / "roads"
sys.path.insert(0, str(ROADS))
import study as roads
from award_road import AwardRoadPolicy
from completed_funding import CompletedFunding

from tools.fast_paired_study import _configure_worker, _single_thread_environment


class TransferSite:
    def act(self, view):
        previous = len(self.decisions)
        action = super().act(view)
        if len(self.decisions) > previous:
            root = self.decisions[-1]
            plan = next(r["site_plan"] for r in root["options"] if r["edge"] == action.target)
            assert plan["site"] == root["target"] and plan["path"][0] == action.target
            self.destination_plan.remember(plan["site"], tuple(plan["path"][1:]))
            self.destination_plan.source = "expansion"
        return action


class GuardedWithSite(TransferSite, AwardRoadPolicy):
    pass


class CompletedWithSite(TransferSite, CompletedFunding):
    pass


def cohorts(stage):
    if stage == "known":
        motivating = json.loads((ROADS / "funding-known-case.json").read_bytes())
        sole = [r for r in roads.read_rows(ROADS / "screen-games.jsonl.gz") if r["root"]]
        assert [r["board"] for r in sole] == [811300095]
        return [(motivating, "completed"), (sole[0], "guarded")]
    fresh = roads.read_rows(ROADS / "funding-independent-games.jsonl.gz")
    return [(r, "completed") for r in fresh if r["root"]][:4]


def compare(task):
    row, style, future = task
    slot = {k: row[k] for k in roads.SLOT}
    root = row["root"]
    seed = roads.ARENA["_key"](811347, slot["board"], future) if future else None
    suffix = (root["version"], seed) if future else None
    base, handoff = (
        (AwardRoadPolicy, GuardedWithSite)
        if style == "guarded"
        else (CompletedFunding, CompletedWithSite)
    )
    results, runs, branches = {}, [], []
    for name, actor in (("edge_only", base), ("remember", handoff)):
        policy = actor()
        end, actions, records = roads.game(slot, policy, suffix)
        assert len(policy.decisions) == 1
        observed = policy.decisions[0]
        assert (observed["version"], observed["selected"], observed["target"]) == (
            root["version"],
            root["selected"],
            root["target"],
        )
        if name == "edge_only" and not future:
            assert roads.result(end) == row["roads"]
        board = roads.ARENA["corrected_game"]().reset(slot["board"]).board
        adjacent = {root["target"]}
        for pair in board.edges:
            if root["target"] in pair:
                adjacent.update(pair)
        delivery = roads.realized(slot, records, root, root["target"], adjacent)
        results[name] = {
            **roads.result(end),
            "acquired": delivery["acquired_turn"],
            "closed": delivery["first_site_or_neighbor_closed_by"],
            "settlements_after_road": [
                [r["turn"], r["target"]]
                for r in records
                if r["actor"] == slot["seat"]
                and r["version"] > root["version"]
                and r["move"] == "BUILD_SETTLEMENT"
            ],
        }
        runs.append(end)
        branches.append(actions)
    assert runs[0]["deck"] == runs[1]["deck"]
    assert all(a == b for a, b in zip(runs[0]["rolls"], runs[1]["rolls"]))
    prefixes = [[e for e in branch if e[0] <= root["version"]] for branch in branches]
    assert prefixes[0] == prefixes[1]
    first = next(([a, b] for a, b in zip(*branches) if a != b), None)
    if first:
        assert first[0][0] > root["version"]
    assert bool(first) == (results["edge_only"]["trace"] != results["remember"]["trace"])
    return {
        **slot,
        "future": future,
        "new_chance": seed,
        "root_version": root["version"],
        "road": root["selected"],
        "site": root["target"],
        "first_later_difference": first,
        **results,
    }


def totals(rows):
    out = {}
    for key, group in (
        ("original", [r for r in rows if r["future"] == 0]),
        ("new_futures", [r for r in rows if r["future"] != 0]),
    ):
        out[key] = {
            "boards": len({r["layout"] for r in group}),
            "futures": len(group),
            "changed_after_road": sum(r["first_later_difference"] is not None for r in group),
        }
        for arm in ("edge_only", "remember"):
            out[key][arm] = {
                "wins": sum(r[arm]["winner"] == r["seat"] for r in group),
                "acquired": sum(r[arm]["acquired"] is not None for r in group),
            }
        differences = [
            int(r["remember"]["winner"] == r["seat"]) - int(r["edge_only"]["winner"] == r["seat"])
            for r in group
        ]
        out[key].update(gained=differences.count(1), lost=differences.count(-1))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("known", "independent"), default="known")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    identity = {
        "stock": roads.pin(),
        "inputs": {
            p.name: roads.sha(p.read_bytes())
            for p in (
                Path(__file__),
                HERE / "PROTOCOL.md",
                ROADS / "completed_funding.py",
                ROADS / "funding-freeze.json",
                ROADS / "funding-known-case.json",
                ROADS / "screen-games.jsonl.gz",
            )
        },
    }
    lock = HERE / "freeze.json"
    if args.mode == "lock":
        assert not lock.exists()
        roads.dump(lock, identity)
        return
    assert json.loads(lock.read_bytes()) == identity
    tasks = [(row, style, future) for row, style in cohorts(args.stage) for future in range(3)]
    path = HERE / (args.stage + "-games.jsonl.gz")
    summary_path = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(compare, tasks))
        roads.write_rows(path, rows)
    rows = roads.read_rows(path)
    for r, (prior, style, future) in zip(rows, tasks, strict=True):
        assert r["future"] == future and all(prior[k] == r[k] for k in roads.SLOT)
    result = {"source_sha256": roads.sha(gzip.decompress(path.read_bytes())), **totals(rows)}
    if args.mode == "run":
        roads.dump(summary_path, result)
    else:
        assert result == json.loads(summary_path.read_bytes())
    if args.mode == "replay" and rows:
        assert roads.encode(compare(tasks[0])) == roads.encode(rows[0])
    print(result, flush=True)


if __name__ == "__main__":
    main()
