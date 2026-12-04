"""Freeze, play, check and replay the paid-route comparison."""

import argparse
import gzip
import json
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from chooser import PurchaseActor, PurchaseChoice

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXPERIMENTS = HERE.parents[1]
PRIOR = EXPERIMENTS / "v8-tactical-decisions"
FOLLOW = runpy.run_path(str(PRIOR / "followthrough/study.py"))
ROADS = FOLLOW["roads"]
SUMMARY = runpy.run_path(str(EXPERIMENTS / "v8-routes-to-ten/audit.py"))["compare"]
ROADS_DIR = PRIOR / "roads"


def pin():
    fingerprints = {
        name: ROADS.sha((HERE / name).read_bytes())
        for name in ("chooser.py", "experiment.py", "PROTOCOL.md")
    }
    return {
        "baseline": ROADS.pin(),
        "candidate_files": fingerprints,
        "source_tactical_revision": "a0d5f6c8",
        "remembered_study": ROADS.sha((PRIOR / "followthrough/study.py").read_bytes()),
        "ordinary_gameplay": "262e7104",
    }


def write_lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    assert ROADS.pin() == json.loads((ROADS_DIR / "freeze.json").read_bytes())["baseline"]
    schedule = {
        "screen": ROADS.PANEL["schedule"](811352, 48),
        "confirmation": ROADS.PANEL["schedule"](811353, 64),
    }
    ids = {s["layout"] for rows in schedule.values() for s in rows}
    assert len(ids) == 112
    previous, schedules = runpy.run_path(str(PRIOR / "audit.py"))["audit_layouts"]()
    assert ids.isdisjoint({s["layout"] for rows in schedules.values() for s in rows})
    past = runpy.run_path(str(PRIOR / "audit.py"))["prior_layouts"]()
    assert ids.isdisjoint(past)
    ROADS.dump(
        path,
        {
            "source": pin(),
            "schedule": schedule,
            "checked_historical_layouts": len(past),
            "previous_tactical_layouts": previous["unique_new_assignments_including_reserves"],
        },
    )


def event_action(move):
    return (
        [move["kind"], move["target"], list(move["give"]), list(move["receive"])]
        if move["kind"] == "MARITIME_TRADE"
        else [move["kind"], move["target"]]
    )


def pair(task):
    slot, suffix = task
    passive = PurchaseActor(passive=True)
    base, a, _ = ROADS.game(slot, passive, suffix)
    if suffix is None and slot["board"] % 1000 < 2:
        native, actions, _ = ROADS.game(slot, PlannerPolicy(), native_stock=True)
        assert native["trace"] == base["trace"] and actions == a
    root = passive.choice.root
    receipt = []
    interrupted = None
    if root is None:
        contender = base
    else:
        player = PurchaseActor()
        contender, b, _ = ROADS.game(slot, player, suffix)
        assert player.choice.root == root and base["deck"] == contender["deck"]
        assert all(x == y for x, y in zip(base["rolls"], contender["rolls"]))
        ea, eb = next((x, y) for x, y in zip(a, b) if x != y)
        assert ea[:4] == eb[:4] == [root["version"], root["turn"], slot["seat"], "act"]
        assert event_action(ea[4]) == root["stock"]
        assert event_action(eb[4]) == root["selected"]["route"][0]
        receipt, interrupted = player.choice.delivered, player.choice.interrupted
        for version, step in receipt:
            assert any(
                e[0] == version
                and e[1:4] == [root["turn"], slot["seat"], "act"]
                and event_action(e[4]) == step
                for e in b
            )
        assert interrupted or [s for _, s in receipt] == root["selected"]["route"]
    return {
        **slot,
        "stock": ROADS.result(base),
        "candidate": ROADS.result(contender),
        "deck": base["deck"],
        "menus": dict(passive.choice.counts),
        "opportunities": passive.choice.samples,
        "root": root,
        "delivered": receipt,
        "interrupted": interrupted,
    }


def evaluate(rows):
    groups = SUMMARY(rows, "purchases", "candidate")
    for f, g in groups.items():
        group = [r for r in rows if f in ("all", r["field"])]
        g["opportunity_boards"] = sum(bool(r["opportunities"]) for r in group)
        g["menus"] = dict(sum((Counter(r["menus"]) for r in group), Counter()))
        g["switches"] = dict(
            Counter(
                r["root"]["stock_family"] + " to " + r["root"]["selected"]["family"]
                for r in group
                if r["root"]
            )
        )
        g["complete_changed_routes"] = sum(bool(r["root"]) and not r["interrupted"] for r in group)
    return groups


def gate(groups):
    all_ = groups["all"]
    return (
        all_["changed_traces"] >= 4
        and all_["gained"] - all_["lost"] >= 2
        and all(groups[f]["gained"] >= groups[f]["lost"] for f in ("mixed", "peers"))
    )


def execute(jobs, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        rows = []
        for i, r in enumerate(pool.map(pair, jobs), 1):
            rows.append(r)
            if i % 8 == 0:
                print(i, "/", len(jobs), flush=True)
        return rows


def anchor():
    expected = next(
        r
        for r in ROADS.read_rows(PRIOR / "followthrough/independent-games.jsonl.gz")
        if r["board"] == 811303033 and r["future"] == 0
    )
    slot = {k: expected[k] for k in ROADS.SLOT}

    class Probe(FOLLOW["CompletedWithSite"]):
        def __init__(self):
            super().__init__()
            self.choose_purchase = PurchaseChoice()
            self.seen = False

        def act(self, view):
            stock = super().act(view)
            if view.context.version == 237 or self.choose_purchase.pending:
                self.seen = True
                return self.choose_purchase.choose(view, stock, self)
            return stock

    probe = Probe()
    raw, events, _ = ROADS.game(slot, probe)
    assert probe.seen and probe.decisions[0]["selected"] == 60
    details = next(r for r in probe.choose_purchase.samples if r["version"] == 237)
    assert details["hand"] == [2, 4, 1, 1, 3] and details["remembered"] == 48
    assert any(
        o["route"] == [["BUILD_ROAD", 65], ["BUILD_SETTLEMENT", 48]] for o in details["offers"]
    )
    assert details["stock_projected_steps"][:2] == [
        ["MARITIME_TRADE", None, [0, 4, 0, 0, 0], [0, 0, 0, 1, 0]],
        ["BUILD_CITY", 19],
    ]
    direct = json.loads((PRIOR / "followthrough/city-or-site.json").read_bytes())["futures"][0]
    reference = direct["stock_city"]["end"]
    if not probe.choose_purchase.root:
        assert ROADS.result(raw) == reference
    elif details["selected"]["route"] == [["BUILD_ROAD", 65], ["BUILD_SETTLEMENT", 48]]:
        assert ROADS.result(raw) == direct["forced_site"]["end"]
    return {
        **slot,
        "version": 237,
        "details": details,
        "selected": next(event_action(e[4]) for e in events if e[0] == 237 and e[3] == "act"),
        "delivered": probe.choose_purchase.delivered,
        "decision_history": ROADS.result(raw),
        "ordinary_city": reference,
        "original_forced_site": direct["forced_site"]["end"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay", "anchor", "forks"))
    p.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    if args.mode == "lock":
        write_lock()
        return
    f = json.loads((HERE / "freeze.json").read_bytes())
    assert f["source"] == pin()
    if args.mode == "anchor":
        report = anchor()
        dest = HERE / "anchor.json"
        if dest.exists():
            assert ROADS.encode(report) == ROADS.encode(json.loads(dest.read_bytes()))
        else:
            ROADS.dump(dest, report)
        print(report["selected"])
        return
    if args.stage == "confirmation":
        assert gate(json.loads((HERE / "screen-summary.json").read_bytes())["groups"])
    slots = f["schedule"][args.stage]
    path = HERE / (args.stage + "-games.jsonl.gz")
    if args.mode == "run":
        ROADS.write_rows(path, execute([(s, None) for s in slots], args.workers))
    rows = ROADS.read_rows(path)
    for r, s in zip(rows, slots, strict=True):
        assert all(r[k] == v for k, v in s.items())
        assert bool(r["root"]) == (r["stock"]["trace"] != r["candidate"]["trace"])
    groups = evaluate(rows)
    report = {
        "groups": groups,
        "advances": gate(groups),
        "source_sha256": ROADS.sha(gzip.decompress(path.read_bytes())),
    }
    dest = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        ROADS.dump(dest, report)
    else:
        assert report == json.loads(dest.read_bytes())
    if args.mode == "replay":
        for field in ("mixed", "peers"):
            r = next(
                (r for r in rows if r["field"] == field and r["root"]),
                next(r for r in rows if r["field"] == field),
            )
            assert ROADS.encode(pair(({k: r[k] for k in ROADS.SLOT}, None))) == ROADS.encode(r)
    if args.mode == "forks":
        changed = [r for r in rows if r["root"]][:2]
        jobs = [
            (
                {k: r[k] for k in ROADS.SLOT},
                (r["root"]["version"], ROADS.ARENA["_key"](811354, r["board"], i)),
            )
            for r in changed
            for i in (1, 2, 3)
        ]
        extra = execute(jobs, args.workers)
        for r, (_, suffix) in zip(extra, jobs, strict=True):
            orig = next(s for s in changed if s["board"] == r["board"])
            assert r["root"] == orig["root"]
            r["suffix_chance"] = suffix[1]
        target = HERE / "forks-games.jsonl.gz"
        if target.exists():
            assert ROADS.encode(extra) == ROADS.encode(ROADS.read_rows(target))
        else:
            ROADS.write_rows(target, extra)
    print(args.stage, groups["all"], flush=True)


if __name__ == "__main__":
    main()
