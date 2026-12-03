"""Evaluate equivalent award roads in the released four-player arena."""

import argparse
import gzip
import json
import math
import runpy
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np
from award_road import AwardRoadPolicy

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
PREV = EXP / "v8-routes-to-ten"
PANEL = runpy.run_path(str(EXP / "v8-strategic-continuations/panel.py"))
ARENA = PANEL["ARENA"]
encode, sha, dump = (ARENA[k] for k in ("encode", "sha", "dump"))
SLOT = ("board", "chance", "layout", "seat", "field")
BASE = "262e7104"


def pin():
    prov = runpy.run_path(str(PREV / "provenance.py"))
    return {
        "commit": BASE,
        "game_sources": prov["gameplay_digest"](),
        "files": {
            p.name: sha(p.read_bytes())
            for p in (
                HERE / "award_road.py",
                Path(__file__),
                HERE / "PROTOCOL.md",
                PREV / "midgame/award-edge-case.json",
                PREV / "provenance.py",
            )
        },
    }


def lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    schedules = {
        s: PANEL["schedule"](domain, 96)
        for s, domain in (("screen", 811300), ("confirmation", 811301))
    }
    current = {b["layout"] for slots in schedules.values() for b in slots}
    paths = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", BASE, "docs/experiments"],
        cwd=EXP.parents[1],
        text=True,
    ).splitlines()
    hashes = runpy.run_path(str(EXP / "v8-strategic-continuations/layouts.py"))["hashes"]
    known = set()
    for p in paths:
        if p.endswith(("freeze.json", "/boards.json")):
            known.update(
                hashes(
                    json.loads(
                        subprocess.check_output(["git", "show", BASE + ":" + p], cwd=EXP.parents[1])
                    )
                )
            )
    assert len(current) == 192 and not current & known
    dump(path, {"baseline": pin(), "historical_layouts": len(known), "schedule": schedules})


class Forced(AwardRoadPolicy):
    """One diagnostic decision, independent of the pricing model."""

    def __init__(self, version, edge):
        super().__init__(shadow=True)
        self.force_version, self.edge = version, edge

    def act(self, view):
        usual = super().act(view)
        if view.context.version != self.force_version:
            return usual
        assert self.menus[-1]["version"] == self.force_version
        assert usual.kind == "BUILD_ROAD" and self.edge in self.menus[-1]["equal_roads"]
        return next(a for a in view.legal_actions if a.kind == usual.kind and a.target == self.edge)


def game(slot, policy, suffix=None, *, native_stock=False):
    records = []
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: policy

    class Record(ARENA["ChanceTape"]):
        def step(self, driver, view, move):
            if suffix and view.context.version >= suffix[0]:
                self.seed = suffix[1]
            result = super().step(driver, view, move)
            if move.kind in ("BUILD_ROAD", "BUILD_SETTLEMENT"):
                players = result.observation.players
                me = slot["seat"]
                records.append(
                    {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "actor": view.player_id,
                        "move": move.kind,
                        "target": move.target,
                        "focal_trail": players[me].longest_road,
                        "focal_points": int(driver.env._actual_vp()[me]),
                        "holder": next((p.player_id for p in players if p.has_longest_road), None),
                    }
                )
            return result

    with (
        patch.dict(sys.modules, {"candidate": shim}),
        patch.dict(ARENA["run_game"].__globals__, {"ChanceTape": Record}),
    ):
        raw, actions = ARENA["run_game"](slot, "stock" if native_stock else "challenger")
    return raw, actions, records


def result(raw):
    return {k: raw[k] for k in ("turn", "points", "winner", "trace")}


def realized(slot, records, root, target, neighbors):
    seat, version = slot["seat"], root["version"]
    events = [e for e in records if e["version"] >= version]
    first = events[0]
    assert first["version"] == version and first["actor"] == seat and first["move"] == "BUILD_ROAD"
    assert (
        first["holder"] == seat
        and first["focal_points"] == root["own"] + 2
        and first["focal_trail"] == root["length"]
    )
    later = [e for e in events[1:] if e["move"] == "BUILD_SETTLEMENT"]
    acquired = next((e for e in later if e["actor"] == seat and e["target"] == target), None)
    denial = next(
        (
            e
            for e in later
            if e["target"] in neighbors and not (e["actor"] == seat and e["target"] == target)
        ),
        None,
    )
    lost = next((e for e in events[1:] if e["holder"] != seat), None)
    return {
        "after_edge": first,
        "acquired_turn": acquired["turn"] if acquired else None,
        "first_site_or_neighbor_closed_by": None if not denial or acquired else denial,
        "award_lost_turn": lost["turn"] if lost else None,
        "award_at_end": events[-1]["holder"] == seat,
        "subsequent_settlements": [[e["turn"], e["target"]] for e in later if e["actor"] == seat],
    }


def verify_pair(slot, root, edge, a, b):
    left, old_events, _ = a
    right, new_events, _ = b
    assert left["deck"] == right["deck"] and all(
        x == y for x, y in zip(left["rolls"], right["rolls"])
    )
    old, new = next((x, y) for x, y in zip(old_events, new_events) if x != y)
    for ev, target in ((old, root["stock"]), (new, edge)):
        assert ev[:4] == [root["version"], root["turn"], slot["seat"], "act"]
        assert (ev[4]["kind"], ev[4]["target"]) == ("BUILD_ROAD", target)


def compare(task):
    slot, suffix, explicit = task
    shadow = AwardRoadPolicy(shadow=True)
    base = game(slot, shadow, suffix)
    if not suffix and slot["board"] % 1000 < 2:
        native = game(slot, PlannerPolicy(), native_stock=True)
        assert native[0]["trace"] == base[0]["trace"] and native[1] == base[1]
    root = next((r for r in shadow.menus if r["status"] == "switch"), None)
    if explicit:
        version, edge, target = explicit
        root = next(r for r in shadow.menus if r["version"] == version)
        alt = game(slot, Forced(version, edge), suffix)
    elif root:
        edge, target = root["selected"], root["target"]
        actor = AwardRoadPolicy()
        alt = game(slot, actor, suffix)
        assert actor.decisions == [root]
    else:
        alt = base
    row = {
        **slot,
        "stock": result(base[0]),
        "roads": result(alt[0]),
        "stock_census": dict(shadow.stats),
        "menus": shadow.menus,
        "root": root,
        "deck": base[0]["deck"],
    }
    if root:
        verify_pair(slot, root, edge, base, alt)
        board = ARENA["corrected_game"]().reset(slot["board"]).board
        neighbors = {target, *[w for x in board.edges if target in x for w in x]}
        row["target"] = target
        row["actual_edge"] = edge
        row["stock_outcome"] = realized(slot, base[2], root, target, neighbors)
        row["roads_outcome"] = realized(slot, alt[2], root, target, neighbors)
    return row


def score(rows):
    groups = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        strata = {}
        for r in group:
            d = int(r["roads"]["winner"] == r["seat"]) - int(r["stock"]["winner"] == r["seat"])
            strata.setdefault((r["field"], r["seat"]), []).append(d)
        ds = [d for cell in strata.values() for d in cell]
        rng = np.random.default_rng(811300)
        boot = sum(
            rng.choice(cell, (20000, len(cell))).sum(axis=1) for cell in strata.values()
        ) / len(ds)
        changes = [r for r in group if r["root"]]
        assert len(changes) == sum(r["roads"]["trace"] != r["stock"]["trace"] for r in group)
        gains, losses = ds.count(1), ds.count(-1)
        counts = sum((Counter(r["stock_census"]) for r in group), Counter())
        groups[field] = {
            "boards": len(ds),
            "stock_wins": sum(r["stock"]["winner"] == r["seat"] for r in group),
            "roads_wins": sum(r["roads"]["winner"] == r["seat"] for r in group),
            "gains": gains,
            "losses": losses,
            "delta_pp": 100 * sum(ds) / len(ds),
            "paired_95_pp": (np.quantile(boot, [0.025, 0.975]) * 100).tolist(),
            "paired_one_sided_p": sum(
                math.comb(gains + losses, j) for j in range(gains, gains + losses + 1)
            )
            / 2 ** (gains + losses),
            "changed": len(changes),
            "stock_census": dict(counts),
            "stock_boards_by_menu": {
                k: sum(r["stock_census"].get(k, 0) > 0 for r in group) for k in counts
            },
            "named_sites_acquired": {
                a: sum(r[a + "_outcome"]["acquired_turn"] is not None for r in changes)
                for a in ("stock", "roads")
            },
            "held_award_at_end": {
                a: sum(r[a + "_outcome"]["award_at_end"] for r in changes)
                for a in ("stock", "roads")
            },
        }
    return groups


def gate(g):
    return (
        g["all"]["changed"] >= 4
        and g["all"]["gains"] - g["all"]["losses"] >= 2
        and all(g[f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
    )


def write_rows(path, rows):
    path.write_bytes(gzip.compress(b"".join(encode(r) + b"\n" for r in rows), mtime=0))


def read_rows(path):
    return list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))


def execute(tasks, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        out = []
        for row in pool.map(compare, tasks):
            out.append(row)
            if len(out) % 8 == 0:
                print("Played", len(out), "/", len(tasks), flush=True)
    return out


def example():
    old = json.loads((PREV / "midgame/award-edge-case.json").read_bytes())
    slot = {k: old[k] for k in SLOT}
    current = compare((slot, None, None))
    forced = compare((slot, None, (old["root_version"], 30, 26)))
    for arm, prior in (("stock", "stock"), ("roads", "terminal")):
        assert forced[arm]["trace"] == old["branches"][prior]["trace"]
    return {"natural": current, "one_edge": forced}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "replay", "case", "forks", "check"))
    p.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    if args.mode == "lock":
        lock()
        return
    manifest = HERE / "freeze.json"
    frozen = json.loads(manifest.read_bytes())
    assert frozen["baseline"] == pin()
    slots = frozen["schedule"][args.stage]
    if args.stage == "confirmation":
        assert gate(score(read_rows(HERE / "screen-games.jsonl.gz")))
    if args.mode == "case":
        data = example()
        dump(HERE / "known-case.json", data)
        print(
            {
                k: [r["root"]["status"] if r["root"] else None, r["roads"]["winner"]]
                for k, r in data.items()
            }
        )
        return
    journal = HERE / (args.stage + "-games.jsonl.gz")
    if args.mode == "run":
        write_rows(journal, execute([(s, None, None) for s in slots], args.workers))
    rows = read_rows(journal)
    assert all(all(s[k] == r[k] for k in SLOT) for s, r in zip(slots, rows, strict=True))
    groups = score(rows)
    summary = {
        "journal_sha256": sha(gzip.decompress(journal.read_bytes())),
        "manifest_sha256": sha(manifest.read_bytes()),
        "groups": groups,
        "advances": gate(groups),
    }
    path = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        dump(path, summary)
    else:
        assert summary == json.loads(path.read_bytes())
    if args.mode == "forks":
        tasks = []
        original = {r["board"]: r for r in rows if r["root"]}
        archive = json.loads((HERE / "known-case.json").read_bytes())["one_edge"]
        selected = [archive, *list(original.values())[:4]]
        for item in selected:
            slot = {k: item[k] for k in SLOT}
            version = item["root"]["version"]
            explicit = (version, item["actual_edge"], item["target"]) if item is archive else None
            for j in range(4):
                seed = ARENA["_key"](item["board"], 811302, j)
                tasks.append((slot, (version, seed), explicit))
        forkr = execute(tasks, args.workers)
        for rr, task in zip(forkr, tasks, strict=True):
            src = archive if rr["board"] == archive["board"] else original[rr["board"]]
            assert encode(rr["root"]) == encode(src["root"])
            rr["suffix_chance"] = task[1][1]
        write_rows(HERE / "forks.jsonl.gz", forkr)
        return
    if args.mode == "replay":
        for f in ("peers", "mixed"):
            row = next(
                (r for r in rows if r["field"] == f and r["root"]),
                next(r for r in rows if r["field"] == f),
            )
            assert encode(compare(({k: row[k] for k in SLOT}, None, None))) == encode(row)
    if args.mode == "check":
        assert encode(example()) == encode(json.loads((HERE / "known-case.json").read_bytes()))
        forks = read_rows(HERE / "forks.jsonl.gz")
        assert len(forks) == 4 * (1 + min(4, groups["all"]["changed"]))
        assert len({r["suffix_chance"] for r in forks}) == len(forks)
    print(groups["all"], flush=True)


if __name__ == "__main__":
    main()
