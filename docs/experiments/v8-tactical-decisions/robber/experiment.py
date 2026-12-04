"""Paired tournament tests for public, resource-by-resource robber choices."""

import argparse
import gzip
import json
import math
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from steal import ARMS, PREVIOUS, checks, choose, forecast, public_history
from study import ARENA, PANEL, Monitor, compact, dump_rows, game, read_rows

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STAGES = {"screen": (811320, 64), "confirmation": (811321, 96)}


class StealPlanner(PlannerPolicy):
    """Use in a native game with active='uniform' or active='belief'."""

    def __init__(self, arms=ARMS, *, active=None, version=None):
        super().__init__()
        self.arms = tuple(arms)
        self.active = active
        self.version = version
        self.roots = {}
        self.counts = {k: Counter() for k in arms}
        self.seen = {}
        self.anchor = None

    def act(self, view):
        parent = super().act(view)
        self.seen.update(
            {(e.sequence, e.kind): e for e in view.events if e.kind.startswith("PLAY_")}
        )
        if (
            parent.kind != "MOVE_ROBBER"
            or view.context.turn_owner != view.player_id
            or parent is self._finisher.certified_action
            or max(p.victory_points for p in view.players if p.player_id != view.player_id) < 7
            or (self.version is not None and view.context.version != self.version)
        ):
            return parent
        pending = [a for a in self.arms if a not in self.roots]
        legal = [a for a in view.legal_actions if a.kind == parent.kind]
        if not pending or len(legal) < 2:
            return parent
        measured = forecast(public_history(view, self.seen), legal)
        selected = parent
        for k in pending:
            self.counts[k]["eligible"] += 1
            if measured is None:
                self.counts[k]["infeasible"] += 1
                continue
            self.counts[k]["evaluated"] += 1
            data, paths = measured
            stock_i = legal.index(parent)
            new = choose(data[k], stock_i, view.player_id)
            if new == stock_i and self.version is None:
                continue
            self.roots[k] = {
                "version": view.context.version,
                "origin": "robber",
                "turn": view.context.turn_number,
                "turn_owner": view.context.turn_owner,
                "own": view.own_victory_points,
                "points": [p.victory_points for p in view.players],
                "stock": data[k][stock_i],
                "selected": data[k][new],
                "changed": new != stock_i,
                "two_road_paths": paths,
            }
            if self.active == k:
                selected = legal[new]
        if self.version is not None and measured is not None:
            self.anchor = measured[0]
        return selected


def paired(job):
    slot, arms, version = job
    monitor = StealPlanner(arms, version=version)
    stock, events = game(slot, monitor)
    changes = {}
    out = {**slot, "stock": compact(stock), "arms": {}}
    for k in arms:
        root = monitor.roots.get(k)
        if version is not None:
            assert root and root["version"] == version
        if root and root["changed"]:
            move = (
                root["version"],
                root["selected"]["decision"]["target"],
                root["selected"]["decision"]["partner"],
            )
            if move not in changes:
                replay = Monitor((), replay=root)
                g, e = game(slot, replay)
                assert replay.visited and g["deck"] == stock["deck"]
                assert all(a == b for a, b in zip(g["rolls"], stock["rolls"]))
                diff = next((a, b) for a, b in zip(events, e) if a != b)
                assert (
                    diff[0][:4]
                    == diff[1][:4]
                    == [root["version"], root["turn"], slot["seat"], "act"]
                )
                for actual, label in zip(diff, ("stock", "selected"), strict=True):
                    assert all(
                        actual[4][key] == value for key, value in root[label]["decision"].items()
                    )
                changes[move] = g
            outcome = changes[move]
        else:
            outcome = stock
        out["arms"][k] = {**compact(outcome), "root": root, "menus": dict(monitor.counts[k])}
    if version is not None:
        out["all_choices"] = monitor.anchor
    return out


def score(rows, arms):
    summary = {}
    for arm in arms:
        summary[arm] = {}
        for field in ("all", "peers", "mixed"):
            group = [r for r in rows if field in ("all", r["field"])]
            counts = Counter()
            menus = Counter()
            strata = {}
            for r in group:
                a, b = r["arms"][arm], r["stock"]
                seat = r["seat"]
                was, now = b["winner"] == seat, a["winner"] == seat
                d = int(now) - int(was)
                assert (a["trace"] != b["trace"]) == bool(a["root"] and a["root"]["changed"])
                counts.update(
                    {
                        "boards": 1,
                        "stock_wins": was,
                        "wins": now,
                        "gains": d > 0,
                        "losses": d < 0,
                        "boards_with_menu": bool(a["menus"].get("evaluated")),
                        "changed": a["trace"] != b["trace"],
                    }
                )
                if a["root"]:
                    deadline = a["root"]["turn"] + 4
                    reached = [g["turn"] >= deadline for g in (b, a)]
                    counts["extra_focal_turn"] += reached == [False, True] and not was
                    counts["lost_focal_turn"] += reached == [True, False] and not now
                menus.update(a["menus"])
                strata.setdefault((r["field"], seat), []).append(d)
            rng = np.random.default_rng(811322)
            sims = sum(rng.choice(s, (16000, len(s))).sum(axis=1) for s in strata.values()) / len(
                group
            )
            flips = counts["gains"] + counts["losses"]
            summary[arm][field] = {
                "counts": dict(counts),
                "menus": dict(menus),
                "delta_pp": 100 * (counts["gains"] - counts["losses"]) / len(group),
                "ci95_pp": (100 * np.quantile(sims, [0.025, 0.975])).tolist(),
                "one_sided_sign_p": sum(
                    math.comb(flips, n) for n in range(counts["gains"], flips + 1)
                )
                / 2**flips,
            }
    return summary


def advanced(result):
    return [
        a
        for a, t in result.items()
        if t["all"]["counts"]["gains"] - t["all"]["counts"]["losses"] >= 2
        and t["all"]["counts"]["changed"] >= 4
        and all(t[f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
    ]


def signature():
    source = runpy.run_path(str(PREVIOUS.parent / "provenance.py"))["gameplay_digest"]()
    paths = [
        HERE / "steal.py",
        HERE / "experiment.py",
        HERE / "PROTOCOL.md",
        PREVIOUS / "model.py",
        PREVIOUS / "study.py",
        PREVIOUS.parent / "provenance.py",
    ]
    return {
        "gameplay": source,
        "files": {str(p.relative_to(HERE.parents[3])): ARENA["sha"](p.read_bytes()) for p in paths},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run", "check", "replay"))
    parser.add_argument("--stage", choices=STAGES, default="screen")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    checks()
    fixed = HERE / "freeze.json"
    if args.mode == "freeze":
        assert not fixed.exists()
        ARENA["dump"](
            fixed,
            {
                "sources": signature(),
                "stages": {s: PANEL["schedule"](*d) for s, d in STAGES.items()},
            },
        )
        return
    locked = json.loads(fixed.read_bytes())
    assert locked["sources"] == signature()
    arms = (
        ARMS
        if args.stage == "screen"
        else advanced(json.loads((HERE / "screen-summary.json").read_bytes())["arms"])
    )
    assert arms
    slots = locked["stages"][args.stage]
    journal = HERE / (args.stage + "-games.jsonl.gz")
    target = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for idx, r in enumerate(pool.map(paired, [(s, arms, None) for s in slots]), 1):
                rows.append(r)
                if idx % 8 == 0:
                    print("verified", idx, "of", len(slots), flush=True)
        dump_rows(journal, rows)
    rows = read_rows(journal)
    assert all(all(r[k] == v for k, v in s.items()) for r, s in zip(rows, slots, strict=True))
    summary = {
        "journal_sha256": ARENA["sha"](gzip.decompress(journal.read_bytes())),
        "arms": score(rows, arms),
    }
    if args.mode == "run":
        ARENA["dump"](target, summary)
    else:
        assert json.loads(target.read_bytes()) == summary
    if args.mode == "replay":
        _configure_worker()
        for a in arms:
            row = next((r for r in rows if r["arms"][a]["root"]), rows[0])
            slot = next(s for s in slots if s["board"] == row["board"])
            actor = StealPlanner((a,), active=a)
            g, _ = game(slot, actor)
            assert compact(g) == {k: row["arms"][a][k] for k in compact(g)}
            assert ARENA["encode"](actor.roots.get(a)) == ARENA["encode"](row["arms"][a]["root"])
    print({a: x["all"] for a, x in summary["arms"].items()}, flush=True)


if __name__ == "__main__":
    main()
