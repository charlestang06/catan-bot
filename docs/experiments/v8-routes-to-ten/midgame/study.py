"""Matched full games, root receipts and counterfactuals for terminal route value."""

import argparse
import gzip
import json
import runpy
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

import numpy as np
from route_value import HERE, OLD, TerminalRoute, history

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

EXPERIMENTS = HERE.parents[1]
PANEL = EXPERIMENTS / "v8-strategic-continuations/panel.py"
lib = runpy.run_path(str(PANEL))
ARENA = lib["ARENA"]
encode, sha = ARENA["encode"], ARENA["sha"]
ARMS = ("stock", "fast", "terminal")
TAPE = ARENA["ChanceTape"]


def actor(mode):
    if mode == "fast":
        return history.Midgame(True)
    return TerminalRoute()


def game(slot, mode, suffix=None):
    policy = PlannerPolicy() if mode == "stock" else actor(mode)
    events = []
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: policy

    class Record(TAPE):
        def step(self, driver, view, move):
            if suffix and view.context.version >= suffix[0]:
                self.seed = suffix[1]
            res = super().step(driver, view, move)
            # Only referee labels use post-step points, kept out of all policy inputs.
            if view.player_id == slot["seat"] and view.context.kind == "PLAY_TURN":
                after = driver.env.observe(slot["seat"]).own_victory_points
                events.append(
                    [view.context.version, view.context.turn_number, move.kind, move.target, after]
                )
            return res

    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(ARENA["run_game"].__globals__, {"ChanceTape": Record}),
    ):
        raw, actions = ARENA["run_game"](slot, "stock" if mode == "stock" else "challenger")
    result = {k: raw[k] for k in ("turn", "points", "winner", "trace")}
    result["root"] = None if mode == "stock" else policy.root
    result["stats"] = {} if mode == "stock" else dict(policy.stats)
    if mode == "terminal":
        result["opportunities"] = policy.opportunities
    return result, events, actions, (raw["deck"], raw["rolls"])


def delivery(events, root):
    if not root:
        return None
    due = root["turn"] + 12
    actions = [e for e in events if e[0] >= root["version"] and e[1] <= due]
    remaining = list(root["steps"])
    completion = None
    first_two = None
    for _, t, kind, target, points in actions:
        if remaining and [kind, target] == list(remaining[0]):
            remaining.pop(0)
            if not remaining:
                completion = t
        if first_two is None and points >= root["own"] + 2:
            first_two = t
    return {
        "exact_route": completion,
        "two_points": first_two,
        "scoring_or_building": [e[1:] for e in actions if e[2] in history.TYPES],
    }


def play(task):
    slot, suffix = task
    row = dict(slot)
    played = {mode: game(slot, mode, suffix) for mode in ARMS}
    stock, _, raw_stock, (deck, rolls) = played["stock"]
    for arm, (result, events, acts, (candidate_deck, dice)) in played.items():
        assert candidate_deck == deck and all(a == b for a, b in zip(rolls, dice))
        if arm != "stock":
            root = result["root"]
            if root:
                divergence = next(
                    (pair for pair in zip(raw_stock, acts) if pair[0] != pair[1]), None
                )
                assert divergence
                for e, key in zip(divergence, ("stock", "selected"), strict=True):
                    assert e[:4] == [root["version"], root["turn"], slot["seat"], "act"]
                    assert [e[4]["kind"], e[4]["target"]] == list(root[key])
            else:
                assert result["trace"] == stock["trace"]
            result["delivery"] = delivery(events, root)
            result["stock_delivery_same_target"] = delivery(played["stock"][1], root)
        row[arm] = result
    return row


def stats(rows):
    summary = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        summary[field] = {}
        for arm, base in (("fast", "stock"), ("terminal", "stock"), ("terminal", "fast")):
            strata = {}
            diffs = []
            for row in group:
                delta = int(row[arm]["winner"] == row["seat"]) - int(
                    row[base]["winner"] == row["seat"]
                )
                diffs.append(delta)
                strata.setdefault((row["field"], row["seat"]), []).append(delta)
            rng = np.random.default_rng(811260)
            boot = sum(rng.choice(d, (20000, len(d))).sum(axis=1) for d in strata.values()) / len(
                diffs
            )
            roots = [r for r in group if r[arm]["root"]]
            summary[field][arm + "_vs_" + base] = {
                "boards": len(group),
                "wins": sum(r[arm]["winner"] == r["seat"] for r in group),
                "baseline_wins": sum(r[base]["winner"] == r["seat"] for r in group),
                "gains": diffs.count(1),
                "losses": diffs.count(-1),
                "delta_pp": 100 * sum(diffs) / len(diffs),
                "ci95_pp": (np.quantile(boot, [0.025, 0.975]) * 100).tolist(),
                "trace_changes": sum(r[arm]["trace"] != r[base]["trace"] for r in group),
                "exposed_boards": sum(r[arm]["stats"].get("opportunities", 0) > 0 for r in group),
                "roots": len(roots),
                "route_families": dict(Counter(r[arm]["root"]["route"] for r in roots)),
                "exact_delivery": sum(r[arm]["delivery"]["exact_route"] is not None for r in roots),
                "stock_exact_delivery_on_same_plan": sum(
                    r[arm]["stock_delivery_same_target"]["exact_route"] is not None for r in roots
                ),
                "two_points": sum(r[arm]["delivery"]["two_points"] is not None for r in roots),
                "stock_two_points": sum(
                    r[arm]["stock_delivery_same_target"]["two_points"] is not None for r in roots
                ),
            }
    return summary


def qualifies(scores):
    full = scores["all"]["terminal_vs_stock"]
    return (
        full["trace_changes"] >= 6
        and full["gains"] - full["losses"] >= 2
        and scores["all"]["terminal_vs_fast"]["delta_pp"] >= 0
        and all(scores[f]["terminal_vs_stock"]["delta_pp"] >= 0 for f in ("peers", "mixed"))
    )


def freeze():
    files = (
        HERE / "route_value.py",
        HERE / "study.py",
        HERE / "PROTOCOL.md",
        OLD,
        PANEL,
        EXPERIMENTS / "v8-expansion-choice/arena.py",
        ARENA["PANEL"],
    )
    root = EXPERIMENTS.parents[1]
    base = "1b6089fc"
    names = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            base,
            "src/colonist_rl",
            "tools",
            "pyproject.toml",
            "uv.lock",
        ],
        cwd=root,
        text=True,
    ).splitlines()
    dependencies = {
        name: sha((root / name).read_bytes())
        for name in names
        if name.endswith(".py") or name in ("pyproject.toml", "uv.lock")
    }
    return {
        "baseline": base,
        "sources": {str(p.relative_to(EXPERIMENTS)): sha(p.read_bytes()) for p in files},
        "game_sources": sha(encode(dependencies)),
    }


def read(stage):
    return [
        json.loads(r)
        for r in gzip.decompress((HERE / (stage + "-games.jsonl.gz")).read_bytes()).splitlines()
    ]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("lock", "run", "check", "replay", "case", "forks"))
    cli.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    cli.add_argument("--workers", type=int, default=2)
    args = cli.parse_args()
    path = HERE / "freeze.json"
    if args.mode == "lock":
        assert not path.exists()
        schedule = {
            s: lib["schedule"](domain, n)
            for s, domain, n in (("screen", 811260, 80), ("confirmation", 811261, 96))
        }
        assert len({r["layout"] for group in schedule.values() for r in group}) == 176
        ARENA["dump"](path, {**freeze(), "schedule": schedule})
        return
    pin = json.loads(path.read_bytes())
    assert all(pin[k] == v for k, v in freeze().items())
    if args.mode == "case":
        archive = json.loads((OLD.parent / "freeze.json").read_bytes())["stages"]["screen"]
        slot = next(s for s in archive if s["board"] == 811220013)
        row = play((slot, None))
        refs = [
            json.loads(r)
            for r in gzip.decompress(
                (OLD.parent / "screen-games.jsonl.gz").read_bytes()
            ).splitlines()
        ]
        ref = next(r for r in refs if r["board"] == slot["board"])
        assert (
            row["stock"]["trace"] == ref["stock"]["trace"]
            and row["fast"]["trace"] == ref["follow"]["trace"]
        )
        ARENA["dump"](HERE / "archive-case.json", row)
        print(
            "Old stock and fastest traces verified", {a: row[a]["winner"] for a in ARMS}, flush=True
        )
        return
    if args.mode == "forks":
        rows = read("screen")
        jobs = []
        for row in [r for r in rows if r["terminal"]["root"]][:4]:
            slot = {k: row[k] for k in ("board", "seat", "field", "layout", "chance")}
            for j in range(2):
                suffix = (
                    row["terminal"]["root"]["version"],
                    ARENA["_key"](slot["board"], 811262, j),
                )
                jobs.append((slot, suffix))
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            out = list(pool.map(play, jobs))
        for (slot, suffix), r in zip(jobs, out, strict=True):
            r["fork_version"], r["suffix_chance"] = suffix
            original = next(row for row in rows if row["board"] == slot["board"])
            assert encode(original["terminal"]["root"]) == encode(r["terminal"]["root"])
        raw = b"".join(encode(r) + b"\n" for r in out)
        (HERE / "forks.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
        print("Verified matched futures", len(out))
        return
    stage = args.stage
    slots = pin["schedule"][stage]
    if stage == "confirmation":
        assert qualifies(stats(read("screen")))
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(play, [(s, None) for s in slots]):
                rows.append(row)
                if len(rows) % 8 == 0:
                    print("Completed", len(rows), "of", len(slots), flush=True)
        raw = b"".join(encode(r) + b"\n" for r in rows)
        (HERE / (stage + "-games.jsonl.gz")).write_bytes(gzip.compress(raw, mtime=0))
    rows = read(stage)
    assert all(all(r[k] == v for k, v in s.items()) for s, r in zip(slots, rows, strict=True))
    score = stats(rows)
    raw = gzip.decompress((HERE / (stage + "-games.jsonl.gz")).read_bytes())
    results = {
        "freeze_sha256": sha(path.read_bytes()),
        "journal_sha256": sha(raw),
        "groups": score,
        "screen_advances": qualifies(score) if stage == "screen" else None,
    }
    result = HERE / (stage + "-summary.json")
    if args.mode == "run":
        ARENA["dump"](result, results)
    else:
        assert results == json.loads(result.read_bytes())
    if args.mode == "replay":
        for f in ("peers", "mixed"):
            sample = next(
                (r for r in rows if r["field"] == f and r["terminal"]["root"]),
                next(r for r in rows if r["field"] == f),
            )
            slot = next(s for s in slots if s["board"] == sample["board"])
            assert encode(play((slot, None))) == encode(sample)
    print(json.dumps(results["groups"]["all"]), flush=True)


if __name__ == "__main__":
    main()
