"""Freeze, play and independently replay matched spending decisions and site outcomes."""

import argparse
import gzip
import hashlib
import json
import math
import runpy
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from player import Spending

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
PROJECT = HERE.parents[3]
sys.path.insert(0, str(EXP / "v8-tactical-decisions/roads"))
import study as arena
from chooser import compact

from colonist_rl.contracts import Action
from colonist_rl.planner.race_to_ten import _as_step

compare = runpy.run_path(str(EXP / "v8-routes-to-ten/audit.py"))["compare"]
FROZEN = "63b5c19e"


def sources():
    inputs = [HERE / name for name in ("player.py", "study.py", "PROTOCOL.md")]
    inputs.append(HERE.parent / "forecast/race.py")
    inputs.extend((HERE.parent / "forecast").glob("model*.json"))
    source_dirs = [
        "src/colonist_rl",
        "tools/fast_paired_study.py",
        "tools/joint_strategy_match.py",
        "docs/experiments/v8-road-continuations/purchases",
        "docs/experiments/v8-routes-to-ten",
        "docs/experiments/v8-tactical-decisions/roads",
        "docs/experiments/v8-expansion-choice",
        "docs/experiments/v8-strategic-continuations",
    ]
    subprocess.run(["git", "diff", "--quiet", FROZEN, "--", *source_dirs], cwd=PROJECT, check=True)
    return {
        "base": FROZEN,
        "digest": {str(p.relative_to(PROJECT)): arena.sha(p.read_bytes()) for p in inputs},
    }


def lock():
    path = HERE / "freeze.json"
    assert not path.exists()
    schedule = {
        n: arena.PANEL["schedule"](d, 64) for n, d in (("screen", 811374), ("confirmation", 811375))
    }
    assert len({s["layout"] for rows in schedule.values() for s in rows}) == 128
    arena.dump(path, {"source": sources(), "schedule": schedule})


def first_event(row, slot, root, site, board):
    neighbors = {site, *(w for e in board.edges if site in e for w in e)}
    event = next(
        (
            e
            for e in row
            if e["version"] >= root["version"]
            and e["move"] == "BUILD_SETTLEMENT"
            and e["target"] in neighbors
        ),
        None,
    )
    if event is None:
        return {"within_eight": "open", "first": None}
    role = "focal" if event["actor"] == slot["seat"] else "rival"
    endpoint = "exact" if event["target"] == site else "adjacent"
    return {
        "within_eight": role + "_" + endpoint if event["turn"] < root["turn"] + 8 else "open",
        "first": [
            event["turn"],
            event["version"],
            event["actor"],
            event["target"],
            role + "_" + endpoint,
        ],
    }


def event_move(event):
    data = event[4]
    return compact(_as_step(Action(**data)))


def pair(task):
    slot, suffix = task
    observer = Spending(passive=True)
    a, ah, ae = arena.game(slot, observer, suffix)
    if suffix is None and slot["board"] % 1000 < 2:
        control, acts, events = arena.game(slot, PlannerPolicy(), native_stock=True)
        assert a["trace"] == control["trace"] and ah == acts and ae == events
    root = observer.root
    delivery = []
    interruption = None
    b, bh, be = a, ah, ae
    if root:
        active = Spending()
        b, bh, be = arena.game(slot, active, suffix)
        assert (
            active.root == root
            and a["deck"] == b["deck"]
            and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        )
        old, new = next((x, y) for x, y in zip(ah, bh) if x != y)
        assert old[:4] == new[:4] == [root["version"], root["turn"], slot["seat"], "act"]
        chosen = next(o for o in root["offers"] if o["site"] == root["selected"])
        assert event_move(old) == root["stock"] and event_move(new) == chosen["path"][0]
        delivery, interruption = active.delivered, active.interrupted
        assert all(
            any(
                e[0] == v and e[1:4] == [root["turn"], slot["seat"], "act"] and event_move(e) == s
                for e in bh
            )
            for v, s in delivery
        )
        assert interruption or [s for _, s in delivery] == chosen["path"]
    board = arena.ARENA["corrected_game"]().reset(slot["board"]).board
    samples = []
    for menu in observer.offers:
        forecasts = []
        for o in menu["offers"]:
            assert math.isclose(
                sum(o["deferred_forecast"]["exact"])
                + sum(o["deferred_forecast"]["adjacent"])
                + o["deferred_forecast"]["open"],
                1,
                abs_tol=2e-5,
            )
            forecasts.append(
                {**o, "natural_outcome": first_event(ae, slot, menu, o["site"], board)}
            )
        samples.append({**menu, "offers": forecasts})
    timeline = None
    if root:
        site = root["selected"]
        timeline = {}
        for label, raw, events, history in (("stock", a, ae, ah), ("candidate", b, be, bh)):
            timeline[label] = {
                "site": first_event(events, slot, root, site, board),
                "stock_site": first_event(events, slot, root, root["stock_site"], board)
                if root["stock_site"] is not None
                else None,
                "purchases": [
                    p for p in raw["purchases"] if root["turn"] <= p[0] < root["turn"] + 9
                ],
                "terminal": history[-1],
                "target": site,
            }
    return {
        **slot,
        "stock": arena.result(a),
        "candidate": arena.result(b),
        "deck": a["deck"],
        "counts": dict(observer.counts),
        "root": root,
        "observed": samples,
        "delivered": delivery,
        "interrupted": interruption,
        "timeline": timeline,
    }


def summary(rows):
    groups = compare(rows, "spending", "candidate")
    for field, g in groups.items():
        group = [r for r in rows if field in ("all", r["field"])]
        changed = [r for r in group if r["root"]]
        menus = [o for r in group for o in r["observed"]]
        quotes = [q for o in menus for q in o["offers"]]
        g.update(
            qualifying_boards=sum(bool(r["observed"]) for r in group),
            compared_menus=len(menus),
            quotes=len(quotes),
            actions=dict(Counter(o["stock"][0] for o in menus)),
            spending_menus=sum(r["counts"].get("spending_menus", 0) for r in group),
            highest_rival_probability=max(
                (q["deferred_forecast"]["rival_first"] for q in quotes), default=0
            ),
            predicted_rival_mean=(
                sum(q["deferred_forecast"]["rival_first"] for q in quotes) / len(quotes)
                if quotes
                else None
            ),
            observed_stock_at_quoted_sites=dict(
                Counter(q["natural_outcome"]["within_eight"] for q in quotes)
            ),
            switched_site_first={
                k: dict(Counter(r["timeline"][k]["site"]["within_eight"] for r in changed))
                for k in ("stock", "candidate")
            },
            complete_routes=sum(not r["interrupted"] for r in changed),
        )
    return groups


def gate(groups):
    g = groups["all"]
    return (
        g["changed_traces"] >= 4
        and g["gained"] - g["lost"] >= 2
        and all(groups[f]["gained"] >= groups[f]["lost"] for f in ("mixed", "peers"))
    )


def run_jobs(tasks, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        results = []
        for row in pool.map(pair, tasks):
            results.append(row)
            if len(results) % 8 == 0:
                print(len(results), "/", len(tasks), flush=True)
        return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("lock", "run", "check", "replay"))
    p.add_argument("--stage", choices=("screen", "confirmation", "futures"), default="screen")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    if args.mode == "lock":
        lock()
        return
    freeze = json.loads((HERE / "freeze.json").read_bytes())
    assert freeze["source"] == sources()
    if args.stage == "confirmation":
        assert gate(json.loads((HERE / "screen-summary.json").read_bytes())["groups"])
    if args.stage == "futures":
        previous = [r for r in arena.read_rows(HERE / "screen-games.jsonl.gz") if r["root"]][:2]
        tasks = [
            (
                {k: r[k] for k in arena.SLOT},
                (r["root"]["version"], arena.ARENA["_key"](811376, r["board"], i)),
            )
            for r in previous
            for i in range(1, 4)
        ]
    else:
        tasks = [(s, None) for s in freeze["schedule"][args.stage]]
    path = HERE / f"{args.stage}-games.jsonl.gz"
    if args.mode == "run":
        arena.write_rows(path, run_jobs(tasks, args.workers))
    rows = arena.read_rows(path)
    for r, (slot, _) in zip(rows, tasks, strict=True):
        assert all(r[k] == v for k, v in slot.items()) and bool(r["root"]) == (
            r["stock"]["trace"] != r["candidate"]["trace"]
        )
        assert all(
            r[arm]["winner"] in range(4) and r[arm]["points"][r[arm]["winner"]] >= 10
            for arm in ("stock", "candidate")
        )
    report = {"sha256": hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest()}
    if args.stage == "futures":
        for r in rows:
            assert r["root"] == next(o["root"] for o in previous if o["board"] == r["board"])
        report["positions"] = [r["board"] for r in previous]
        report["outcomes"] = [
            [r["board"], task[1][1], r["stock"]["winner"], r["candidate"]["winner"]]
            for r, task in zip(rows, tasks, strict=True)
        ]
    else:
        report["groups"] = summary(rows)
        report["advances"] = gate(report["groups"])
    dest = HERE / f"{args.stage}-summary.json"
    if args.mode == "run":
        arena.dump(dest, report)
    else:
        assert report == json.loads(dest.read_bytes())
    if args.mode == "replay" and rows:
        for field in ("peers", "mixed"):
            indices = [i for i, r in enumerate(rows) if r["field"] == field]
            if indices:
                i = max(indices, key=lambda i: (bool(rows[i]["root"]), bool(rows[i]["observed"])))
                assert arena.encode(pair(tasks[i])) == arena.encode(rows[i])
    print(report.get("groups", {}).get("all", report), flush=True)


if __name__ == "__main__":
    main()
