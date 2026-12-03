"""Matched stock games with two prespecified finish-only defensive interventions."""

import argparse
import gzip
import hashlib
import json
import runpy
import subprocess
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np
from model import ARMS, affordable, forecast, identity, options, select

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PRIOR = HERE.parents[1] / "v8-strategic-continuations"
PANEL = runpy.run_path(str(PRIOR / "panel.py"))
ARENA = PANEL["ARENA"]
STAGES = {"screen": (811270, 64), "confirmation": (811271, 96)}
PROBES = {811210084: "robber", 811210019: "trade", 811210054: "trade"}


def compact(raw):
    return {k: raw[k] for k in ("winner", "turn", "points", "trace", "deck", "offers", "accepted")}


class Monitor(PlannerPolicy):
    def __init__(self, arms, replay=None, probe=None):
        super().__init__()
        self.arms = arms
        self.replay = replay
        self.probe = probe
        self.roots = {}
        self.counts = {arm: Counter() for arm in arms}
        self.visited = False

    def consult(self, view, parent, kind):
        if self.replay:
            row = self.replay
            if row["version"] == view.context.version and kind == row["origin"]:
                assert not self.visited and identity(parent) == row["stock"]["decision"]
                self.visited = True
                return next(
                    a
                    for a in options(view, parent, kind)
                    if identity(a) == row["selected"]["decision"]
                )
            return parent
        if self.probe and (view.context.version, kind) != self.probe:
            return parent
        pending = [a for a in self.arms if a not in self.roots]
        if (
            not pending
            or max(view.own_victory_points, *(p.victory_points for p in view.players)) < 7
        ):
            return parent
        choices = options(view, parent, kind)
        stock_idx = choices.index(parent)
        if len(choices) < 2:
            return parent
        result = forecast(view, parent, choices, kind)
        for arm in pending:
            ctr = self.counts[arm]
            ctr[kind + "_late"] += 1
            if result is None:
                ctr[kind + "_infeasible"] += 1
                continue
            ctr[kind + "_evaluated"] += 1
            rows = result[arm]
            selection = select(rows, stock_idx, view.player_id, kind)
            if selection == stock_idx and not self.probe:
                continue
            self.roots[arm] = {
                "origin": kind,
                "version": view.context.version,
                "turn": view.context.turn_number,
                "turn_owner": view.context.turn_owner,
                "own_points": view.own_victory_points,
                "points": [p.victory_points for p in view.players],
                "resources": [p.resource_count for p in view.players],
                "held_development": [p.development_count for p in view.players],
                "offer": identity(view.context.offer) if view.context.offer else None,
                "stock": rows[stock_idx],
                "selected": rows[selection],
                "changed": selection != stock_idx,
            }
        return parent

    def act(self, view):
        parent = super().act(view)
        if parent.kind == "MOVE_ROBBER" and len(view.legal_actions) > 1:
            return self.consult(view, parent, "robber")
        if view.context.offer is not None and len(view.legal_actions) > 1:
            return self.consult(view, parent, "incoming")
        return parent

    def propose(self, view):
        parent = super().propose(view)
        if parent is not None:
            return self.consult(view, parent, "outgoing")
        return parent


def game(slot, monitor):
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = None
    policies = iter((monitor, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()))
    run = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": shim}),
        patch.dict(run.__globals__, {"PlannerPolicy": lambda: next(policies)}),
    ):
        return run(slot, "stock")


def reply(events, row):
    v = row["version"]
    if row["origin"] == "robber":
        return None
    if row["origin"] == "outgoing":
        if not any(e[0] == v and e[3] == "offer" for e in events):
            return "no_offer"
        v += 1
    return next(e[4]["kind"] for e in events if e[0] == v and e[3] == "act")


def paired(job):
    slot, arms, probe = job
    monitor = Monitor(arms, probe=probe)
    base, events = game(slot, monitor)
    result = {**slot, "stock": compact(base), "arms": {}}
    prior = {}
    for arm in arms:
        root = monitor.roots.get(arm)
        if probe:
            assert root and root["version"] == probe[0]
        if root and root["changed"]:
            key = (root["version"], json.dumps(root["selected"]["decision"], sort_keys=True))
            if key in prior:
                raw, changes = prior[key]
            else:
                forced = Monitor((), replay=root)
                raw, changes = game(slot, forced)
                assert forced.visited
                prior[key] = raw, changes
            assert raw["deck"] == base["deck"]
            assert all(a == b for a, b in zip(raw["rolls"], base["rolls"]))
            first = next(((a, b) for a, b in zip(events, changes) if a != b), None)
            assert first and first[0][:2] == first[1][:2] == [root["version"], root["turn"]]
            assert raw["trace"] != base["trace"]
        else:
            raw, changes = base, events
        result["arms"][arm] = {
            **compact(raw),
            "root": root,
            "counts": dict(monitor.counts[arm]),
            "responses": [reply(events, root), reply(changes, root)] if root else [],
        }
    return result


def summarize(rows, arms):
    summary = {}
    for arm in arms:
        groups = {}
        for f in ("all", "peers", "mixed"):
            group = [r for r in rows if f in ("all", r["field"])]
            cells = {}
            counts, menus, kinds = Counter(), Counter(), Counter()
            for r in group:
                a, b, s = r["arms"][arm], r["stock"], r["seat"]
                old, new = b["winner"] == s, a["winner"] == s
                counts.update(
                    {
                        "boards": 1,
                        "stock_wins": old,
                        "wins": new,
                        "gained": new and not old,
                        "lost": old and not new,
                    }
                )
                cells.setdefault((s, r["field"]), []).append(int(new) - int(old))
                menus.update(a["counts"])
                if not a["root"] or not a["root"]["changed"]:
                    assert a["trace"] == b["trace"]
                    continue
                q = a["root"]
                counts["changed"] += 1
                kinds[q["origin"]] += 1
                deadline = q["turn"] + ((s - q["turn_owner"]) % 4 or 4)
                lost_before = [g["turn"] < deadline and g["winner"] != s for g in (b, a)]
                counts["bought_turn"] += lost_before == [True, False]
                counts["surrendered_turn"] += lost_before == [False, True]
                counts["bought_turn_then_won"] += lost_before == [True, False] and new
                counts["changed_with_port_win_in_either"] += (
                    max(q[k]["port_wins"] for k in ("stock", "selected")) > 0
                )
                counts["changed_with_card_win_in_either"] += (
                    max(q[k]["card_wins"] for k in ("stock", "selected")) > 0
                )
            rng = np.random.default_rng(811272)
            draws = sum(rng.choice(v, (16000, len(v))).sum(axis=1) for v in cells.values()) / len(
                group
            )
            groups[f] = {
                "counts": dict(counts),
                "menus": dict(menus),
                "kinds": dict(kinds),
                "delta_pp": 100 * (counts["wins"] - counts["stock_wins"]) / len(group),
                "ci95_pp": (100 * np.quantile(draws, [0.025, 0.975])).tolist(),
            }
        summary[arm] = groups
    return summary


def advanced(report):
    return [
        a
        for a in ARMS
        if report[a]["all"]["counts"]["wins"] - report[a]["all"]["counts"]["stock_wins"] >= 2
        and report[a]["all"]["counts"].get("changed", 0) >= 4
        and all(report[a][f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
    ]


def signature():
    gamepaths = subprocess.check_output(
        [
            "git",
            "ls-files",
            "src/colonist_rl/*.py",
            "tools/fast_paired_study.py",
            "tools/joint_strategy_match.py",
            "pyproject.toml",
            "uv.lock",
        ],
        cwd=ROOT,
        text=True,
    ).splitlines()
    digest = hashlib.sha256()
    for p in sorted(gamepaths):
        digest.update(p.encode() + b"\0" + (ROOT / p).read_bytes() + b"\0")
    files = [
        HERE / "PROTOCOL.md",
        HERE / "study.py",
        HERE / "model.py",
        PRIOR / "panel.py",
        HERE.parents[1] / "v8-expansion-choice/arena.py",
        ARENA["PANEL"],
    ]
    return {
        "study_files": {str(p.relative_to(ROOT)): ARENA["sha"](p.read_bytes()) for p in files},
        "tracked_game_sources": digest.hexdigest(),
    }


def read_rows(path):
    return list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))


def dump_rows(path, rows):
    binary = b"".join(ARENA["encode"](r) + b"\n" for r in rows)
    path.write_bytes(gzip.compress(binary, mtime=0))


def smoke():
    hand = np.array([[0, 0, 0, 1, 3], [3, 0, 0, 0, 3], [0, 0, 0, 0, 3]])
    bank = np.full_like(hand, 8)
    rates = np.array([3, 4, 4, 4, 4])
    price = np.array([0, 0, 0, 2, 3])
    assert affordable(hand, bank, price, rates).tolist() == [False, False, False]
    assert affordable(hand, bank, price, rates, 2).tolist() == [True, True, True]
    bank[:, 3] = 0
    assert not affordable(hand, bank, price, rates, 2).any()
    assert affordable(np.array([[6, 0, 0, 0, 3]]), np.full((1, 5), 4), price, rates)[0]
    rows = [{"wins": w} for w in ([0, 2, 0, 0], [0, 2, 0, 0], [0, 0, 0, 0], [1, 3, 0, 0])]
    assert select(rows, 0, 0, "incoming") == 2 and select(rows, 0, 0, "robber") == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "run", "check", "probe", "replay"))
    parser.add_argument("--stage", choices=STAGES, default="screen")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    smoke()
    freeze_path = HERE / "freeze.json"
    if args.mode == "freeze":
        assert not freeze_path.exists()
        stages = {k: PANEL["schedule"](*v) for k, v in STAGES.items()}
        ids = [r["layout"] for s in stages.values() for r in s]
        assert len(set(ids)) == len(ids)
        ARENA["dump"](
            freeze_path,
            {
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                ).strip(),
                "identity": signature(),
                "stages": stages,
            },
        )
        return
    fixed = json.loads(freeze_path.read_bytes())
    assert fixed["identity"] == signature()
    arms = list(ARMS)
    if args.stage == "confirmation":
        arms = advanced(json.loads((HERE / "screen-summary.json").read_bytes())["arms"])
        assert arms
    if args.mode == "probe":
        prev = read_rows(PRIOR / "endgame/screen-games.jsonl.gz")
        cases = []
        for r in prev:
            if r["board"] not in PROBES:
                continue
            old = r["arms"][PROBES[r["board"]]]["root"]
            slot = {k: r[k] for k in ("board", "seat", "chance", "layout", "field")}
            new = paired((slot, arms, (old["version"], old["origin"])))
            assert new["stock"]["trace"] == r["stock"]["trace"]
            new["original_study"] = {
                k: r["arms"][PROBES[r["board"]]][k] for k in ("winner", "turn", "points")
            }
            new["old_decision"] = old["selected"]["decision"]
            cases.append(new)
        assert len(cases) == len(PROBES)
        ARENA["dump"](HERE / "known-cases.json", cases)
        return
    slots = fixed["stages"][args.stage]
    journal = HERE / (args.stage + "-games.jsonl.gz")
    report = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as workers,
        ):
            rows = []
            for i, r in enumerate(workers.map(paired, [(s, arms, None) for s in slots]), 1):
                rows.append(r)
                if i % 8 == 0:
                    print("verified", i, "of", len(slots), flush=True)
        dump_rows(journal, rows)
    rows = read_rows(journal)
    assert all(all(r[k] == s[k] for k in s) for r, s in zip(rows, slots, strict=True))
    full = {
        "journal_sha256": ARENA["sha"](gzip.decompress(journal.read_bytes())),
        "arms": summarize(rows, arms),
    }
    if args.mode == "run":
        ARENA["dump"](report, full)
    else:
        assert json.loads(report.read_bytes()) == full
    if args.mode == "replay":
        _configure_worker()
        indices = {0}
        for arm in arms:
            hit = next((i for i, q in enumerate(rows) if q["arms"][arm]["root"]), None)
            if hit is not None:
                indices.add(hit)
        for i in sorted(indices):
            assert ARENA["encode"](paired((slots[i], arms, None))) == ARENA["encode"](rows[i])
    print({a: d["all"] for a, d in full["arms"].items()}, flush=True)


if __name__ == "__main__":
    main()
