"""Run the frozen payout-aware Monopoly policy on paired physical boards."""

import argparse
import gzip
import json
import math
import runpy
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

import numpy as np
from payout import FINISH, HERE, MONO, PayoutPlanner

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

STUDIES = HERE.parents[1]
ROOT = HERE.parents[3]
BASE = "262e7104"
PANEL = runpy.run_path(str(STUDIES / "v8-strategic-continuations/panel.py"))
ARENA = PANEL["ARENA"]
SLOT = ("board", "field", "seat", "layout", "chance")
ARCHIVES = ("archive-boards.jsonl.gz", "fresh-boards.jsonl.gz")


def records(path):
    return [json.loads(row) for row in gzip.decompress(path.read_bytes()).splitlines()]


def archive():
    return [r for name in ARCHIVES for r in records(FINISH / name) if r["counts"].get(MONO)]


def pin():
    previous = STUDIES / "v8-routes-to-ten/provenance.py"
    digest = runpy.run_path(str(previous))["gameplay_digest"]()
    files = [
        HERE / "payout.py",
        HERE / "study.py",
        HERE / "PROTOCOL.md",
        previous,
        FINISH / "cards.py",
        STUDIES / "v8-strategic-continuations/plenty/study.py",
        *[FINISH / n for n in ARCHIVES],
    ]
    return {
        "stock_gameplay": digest,
        "engine": ARENA["verify_engine_installation"](),
        "sources": {str(p.relative_to(ROOT)): ARENA["sha"](p.read_bytes()) for p in files},
    }


def lock():
    dest = HERE / "freeze.json"
    assert not dest.exists()
    sets = {
        k: PANEL["schedule"](domain, count)
        for k, domain, count in (("screen", 811310, 80), ("confirmation", 811311, 96))
    }
    fresh = {r["layout"] for g in sets.values() for r in g}
    assert len(fresh) == 176
    hashes = runpy.run_path(str(STUDIES / "v8-strategic-continuations/layouts.py"))["hashes"]
    prior = set()
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"], cwd=ROOT, text=True
    ).splitlines()
    for name in names:
        if name.endswith(("freeze.json", "/boards.json")):
            prior.update(
                hashes(
                    json.loads(
                        subprocess.check_output(["git", "show", BASE + ":" + name], cwd=ROOT)
                    )
                )
            )
    assert not prior & fresh
    sets["archive"] = [{k: r[k] for k in SLOT} for r in archive()]
    ARENA["dump"](
        dest,
        {
            "baseline": BASE,
            "registered_layouts_checked": len(prior),
            "input": pin(),
            "schedule": sets,
        },
    )


def native(slot, policy):
    # Use the same market, specialist seats, turn-indexed chance, deck and legal menus.
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    actors = iter((policy, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()))
    runner = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": shim}),
        patch.dict(runner.__globals__, {"PlannerPolicy": lambda: next(actors)}),
    ):
        return runner(slot, "stock")


def compact(x):
    return {k: x[k] for k in ("winner", "points", "turn", "trace")}


def pair(task):
    slot, archived = task
    policy = PayoutPlanner()
    challenger, actions = native(slot, policy)
    root = policy.root
    if root or archived or slot["board"] % 1000 < 2:
        stock, other = native(slot, PlannerPolicy())
        if archived:
            assert compact(stock) == archived
        assert stock["deck"] == challenger["deck"] and all(
            x == y for x, y in zip(stock["rolls"], challenger["rolls"])
        )
        if root:
            old, new = next((a, b) for a, b in zip(other, actions) if a != b)
            for e, key in ((old, "stock"), (new, "selected")):
                assert e[:4] == [root["version"], root["turn"], slot["seat"], "act"]
                assert [e[-1]["kind"], e[-1]["resource"]] == root[key]
            root["actual_haul_if_observed"] = policy.observed
            root["native_continuations"] = {
                k: [
                    e
                    for e in evs
                    if e[2] == slot["seat"]
                    and e[0] >= root["version"]
                    and e[1] in (root["turn"], root["turn"] + 4)
                ]
                for k, evs in (("stock", other), ("payout", actions))
            }
        else:
            assert stock == challenger
    else:
        stock = challenger
    return {
        **slot,
        "stock": compact(stock),
        "payout": compact(challenger),
        "root": root,
        "menus": dict(policy.counts),
        "eligible_turns_until_change": len(policy.turns),
    }


def summary(rows):
    out = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field == "all" or r["field"] == field]
        n = len(group)
        delta = [
            int(r["payout"]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            for r in group
        ]
        strata = {}
        for r, d in zip(group, delta, strict=True):
            strata.setdefault((r["seat"], r["field"]), []).append(d)
        rng = np.random.default_rng(811316)
        bootstrap = sum(rng.choice(ds, (12000, len(ds))).sum(axis=1) for ds in strata.values()) / n
        gain, loss = delta.count(1), delta.count(-1)
        out[field] = {
            "boards": n,
            "stock_wins": sum(r["stock"]["winner"] == r["seat"] for r in group),
            "payout_wins": sum(r["payout"]["winner"] == r["seat"] for r in group),
            "changed": sum(bool(r["root"]) for r in group),
            "gained": gain,
            "lost": loss,
            "eligible_boards": sum(bool(r["menus"]) for r in group),
            "eligible_turns_until_change": sum(r["eligible_turns_until_change"] for r in group),
            "menus": dict(sum((Counter(r["menus"]) for r in group), Counter())),
            "changed_from": dict(Counter(r["root"]["stock"][0] for r in group if r["root"])),
            "delta_pp": 100 * sum(delta) / n,
            "paired_ci95_pp": (100 * np.quantile(bootstrap, [0.025, 0.975])).tolist(),
            "paired_one_sided_p": sum(
                math.comb(gain + loss, j) for j in range(gain, gain + loss + 1)
            )
            / 2 ** (gain + loss),
        }
    return out


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("mode", choices=["lock", "run", "check", "replay"])
    arg.add_argument("--stage", choices=["screen", "archive", "confirmation"], default="screen")
    arg.add_argument("--workers", type=int, default=3)
    args = arg.parse_args()
    if args.mode == "lock":
        lock()
        return
    f = json.loads((HERE / "freeze.json").read_bytes())
    assert f["input"] == pin()
    if args.stage == "confirmation":
        s = json.loads((HERE / "screen-summary.json").read_bytes())["groups"]
        assert (
            s["all"]["gained"] - s["all"]["lost"] >= 2
            and s["all"]["changed"] >= 4
            and min(s[k]["delta_pp"] for k in ("mixed", "peers")) >= 0
        )
    slots = f["schedule"][args.stage]
    references = {r["board"]: r["stock"] for r in archive()} if args.stage == "archive" else {}
    tasks = [(s, references.get(s["board"])) for s in slots]
    path = HERE / (args.stage + "-games.jsonl.gz")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for i, row in enumerate(pool.map(pair, tasks), 1):
                rows.append(row)
                if i % 8 == 0:
                    print(args.stage, i, "/", len(slots), flush=True)
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    rows = records(path)
    for r, s in zip(rows, slots, strict=True):
        assert {k: r[k] for k in SLOT} == s
        assert bool(r["root"]) == (r["payout"]["trace"] != r["stock"]["trace"])
    result = {
        "journal_sha256": ARENA["sha"](gzip.decompress(path.read_bytes())),
        "groups": summary(rows),
    }
    dest = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        ARENA["dump"](dest, result)
    else:
        assert result == json.loads(dest.read_bytes())
    if args.mode == "replay":
        for field in ("peers", "mixed"):
            idx = next(
                (i for i, r in enumerate(rows) if r["field"] == field and r["root"]),
                next(i for i, r in enumerate(rows) if r["field"] == field),
            )
            assert ARENA["encode"](pair(tasks[idx])) == ARENA["encode"](rows[idx])
    print(result["groups"]["all"])


if __name__ == "__main__":
    main()
