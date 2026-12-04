"""Measure the frozen Year of Plenty rule after the ordinary action has been chosen."""

import gzip
import hashlib
import json
import os
import platform
import random
import runpy
import sys
from collections import Counter
from copy import copy
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import Action
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker

HERE = Path(__file__).resolve().parent
STUDY = runpy.run_path(str(HERE / "study.py"))
ROUNDS = 11
PLOT_QUANTILES = (0.5, 0.95)


def observations():
    base = HERE.parents[3] / "datasets/stac-decisions-v1"
    groups = {"outside_score": [], "late_no_legal_card": [], "late_with_card": []}
    by_split = {}
    for split in ("development", "holdout"):
        counts = Counter()
        games = {key: set() for key in groups}
        with gzip.open(base / split / "decisions.jsonl.gz", "rt") as fh:
            for row in map(json.loads, fh):
                if row["kind"] != "ordinary":
                    continue
                data = row["observation"]["observation"]
                ctx = data["context"]
                if (
                    ctx["kind"] != "PLAY_TURN"
                    or not ctx["has_rolled"]
                    or ctx["free_roads"]
                    or ctx["offer"] is not None
                    or ctx["turn_owner"] != data["player_id"]
                ):
                    continue
                me = next(p for p in data["players"] if p["player_id"] == data["player_id"])
                points = me["victory_points"] + data["development"][-1]
                if not 7 <= points <= 9:
                    kind = "outside_score"
                elif any(a["kind"] == STUDY["CARD"] for a in data["legal_actions"]):
                    assert not ctx["has_played_development_card"]
                    kind = "late_with_card"
                else:
                    kind = "late_no_legal_card"
                counts[kind] += 1
                games[kind].add(row["game_id"])
                groups[kind].append((row["id"], row["observation"]))
        by_split[split] = {k: {"menus": counts[k], "games": len(games[k])} for k in groups}
    sampled = []
    totals = {key: len(rows) for key, rows in groups.items()}
    for kind, rows in groups.items():
        picks = (
            range(len(rows))
            if kind == "late_with_card"
            else np.linspace(0, len(rows) - 1, 32, dtype=int)
        )
        assert len(set(picks)) == len(picks)
        for i in picks:
            identifier, raw = rows[i]
            view = view_from_dict(raw)
            assert STUDY["eligible"](view) == (kind == "late_with_card")
            policy = STUDY["Plenty"]()
            action = PlannerPolicy.act(policy, view)
            assert any(a is action for a in view.legal_actions)
            sampled.append((kind, identifier, policy, view, action))
    return totals, by_split, sampled


def archived_root():
    original = next(r for r in STUDY["PRIOR"]["archived"]() if r["board"] == 999342111)
    slot = {k: original[k] for k in ("board", "seat", "field", "layout", "chance")}
    route = None

    class Reached(Exception):
        pass

    class Capture(STUDY["Plenty"]):
        def act(self, view):
            nonlocal route
            action = super().act(view)
            if self.root:
                stock = Action(**self.root["stock"])
                stock = next(a for a in view.legal_actions if a == stock)
                assert self.root["version"] == 349 and self.root["turn"] == 85
                assert len(self.root["path"]) == 4 and action.kind == STUDY["CARD"]
                route = ("archived_win", "999342111:349", self, view, stock)
                raise Reached()
            return action

    focal = Capture()
    actors = iter((focal, PlannerPolicy(), PlannerPolicy(), PlannerPolicy()))
    arena = STUDY["ARENA"]["run_game"]
    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    try:
        with (
            patch.dict(sys.modules, {"candidate": stub}),
            patch.dict(arena.__globals__, {"PlannerPolicy": lambda: next(actors)}),
        ):
            arena(slot, "stock")
    except Reached:
        pass
    assert route is not None
    return route


def measure(item):
    kind, identifier, source, view, stock = item
    batch = 1 if STUDY["eligible"](view) else 256

    def replay_stock(self, observation):
        return stock

    def block(probe, count):
        copies = [copy(source) for _ in range(count)]
        for instance in copies:
            instance.root, instance.pending, instance.menus, instance.guarded = None, (), 0, 0
            instance.turns = set()
        start_cpu = process_time_ns()
        start = perf_counter_ns()
        for instance in copies:
            result = probe(instance, view)
        wall = perf_counter_ns() - start
        cpu = process_time_ns() - start_cpu
        assert any(a is result for a in view.legal_actions)
        return wall / count, cpu / count, copies[0]

    plenty_act = STUDY["Plenty"].act
    with patch.object(PlannerPolicy, "act", replay_stock):
        _, _, warm = block(plenty_act, 1)
        disposition = (
            "existing_win_guard"
            if warm.guarded
            else "proven_finish"
            if warm.root
            else "no_proof"
            if warm.menus
            else "ineligible"
        )
        assert kind != "archived_win" or disposition == "proven_finish"
        samples = []
        for i in range(ROUNDS):
            order = (replay_stock, plenty_act) if i % 2 == 0 else (plenty_act, replay_stock)
            measurements = {fn: block(fn, batch)[:2] for fn in order}
            base, rule = measurements[replay_stock], measurements[plenty_act]
            samples.append([base[0], rule[0], rule[0] - base[0], rule[1] - base[1]])
    return {
        "id": identifier,
        "group": kind,
        "disposition": disposition,
        "legal_menu": len(view.legal_actions),
        "card_options": sum(a.kind == STUDY["CARD"] for a in view.legal_actions),
        "batch": batch,
        "base_median_us": float(np.median([s[0] for s in samples]) / 1000),
        "rule_median_us": float(np.median([s[1] for s in samples]) / 1000),
        "extra_wall_median_p95_us": (
            np.quantile([s[2] for s in samples], PLOT_QUANTILES) / 1000
        ).tolist(),
        "extra_cpu_median_us": float(np.median([s[3] for s in samples]) / 1000),
    }


def main():
    _configure_worker()
    totals, splits, items = observations()
    items.append(archived_root())
    random.Random(811240).shuffle(items)
    load_before = os.getloadavg()
    rows = [measure(item) for item in items]
    groups = {}
    for group in (*totals, "archived_win"):
        subset = [r for r in rows if r["group"] == group]
        groups[group] = {
            "sampled": len(subset),
            "dispositions": dict(Counter(r["disposition"] for r in subset)),
            "per_menu_extra_wall_median_p95_us": np.quantile(
                [r["extra_wall_median_p95_us"][0] for r in subset], PLOT_QUANTILES
            ).tolist(),
            "per_menu_extra_cpu_median_us": float(
                np.median([r["extra_cpu_median_us"] for r in subset])
            ),
        }
    result = {
        "rule_sha256": hashlib.sha256((HERE / "study.py").read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "macos": platform.mac_ver()[0],
        "architecture": platform.machine(),
        "logical_cpus": os.cpu_count(),
        "load_before_1_5_15m": load_before,
        "load_after_1_5_15m": os.getloadavg(),
        "rounds": ROUNDS,
        "totals": totals,
        "splits": splits,
        "groups": groups,
        "menus": rows,
    }
    (HERE / "latency.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(groups))


if __name__ == "__main__":
    main()
