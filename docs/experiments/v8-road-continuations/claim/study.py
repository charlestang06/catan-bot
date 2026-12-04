"""Run the frozen paired four-player test for paid multi-road claims."""

import argparse
import json
import math
import runpy
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from claim import ClaimPlanner

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
OLD = EXP / "v8-tactical-decisions/roads"
sys.path.insert(0, str(OLD))
ROADS = runpy.run_path(str(OLD / "study.py"))
COMPARE = runpy.run_path(str(EXP / "v8-routes-to-ten/audit.py"))["compare"]
dump, sha, encode = (ROADS[k] for k in ("dump", "sha", "encode"))


def inputs():
    return {
        "baseline": ROADS["pin"](),
        "study": {f: sha((HERE / f).read_bytes()) for f in ("claim.py", "PROTOCOL.md", "study.py")},
    }


def compare(slot):
    player = ClaimPlanner()
    alternative, moves, events = ROADS["game"](slot, player)
    decision = player.decisions[0] if player.decisions else None
    if decision or slot["board"] % 1000 < 2:
        stock, old, _ = ROADS["game"](slot, PlannerPolicy(), native_stock=True)
        assert stock["deck"] == alternative["deck"] and all(
            a == b for a, b in zip(stock["rolls"], alternative["rolls"])
        )
        if decision:
            before, after = next((a, b) for a, b in zip(old, moves) if a != b)
            assert (
                before[:4]
                == after[:4]
                == [decision["version"], decision["turn"], slot["seat"], "act"]
            )
            assert [before[4]["kind"], before[4]["target"]] == decision["stock"]
            assert [after[4]["kind"], after[4]["target"]] == ["BUILD_ROAD", decision["route"][0]]
        else:
            assert stock["trace"] == alternative["trace"] and old == moves
    else:
        stock = alternative
    result = {"stock": ROADS["result"](stock), "claim": ROADS["result"](alternative)}
    if decision:
        for version, edge in player.receipts:
            ev = next(e for e in events if e["version"] == version)
            assert (ev["actor"], ev["move"], ev["target"]) == (slot["seat"], "BUILD_ROAD", edge)
        last = next(e for e in events if e["version"] == player.receipts[-1][0])
        complete = len(player.receipts) == len(decision["route"])
        if complete:
            assert (
                last["holder"] == slot["seat"] and last["focal_points"] == decision["claim_score"]
            )
        decision = dict(
            decision, played=player.receipts, completed_claim=complete, last_native_purchase=last
        )
    return {
        **slot,
        **result,
        "deck": stock["deck"],
        "decision": decision,
        "stats": dict(player.stats),
    }


def summarize(rows):
    scores = COMPARE(rows, "claim", "claim")
    counters = sum((Counter(r["stats"]) for r in rows), Counter())
    boards = {key: sum(r["stats"].get(key, 0) > 0 for r in rows) for key in counters}
    full = scores["all"]
    gate = (
        full["changed_traces"] >= 4
        and full["gained"] - full["lost"] >= 2
        and all(scores[f]["gained"] >= scores[f]["lost"] for f in ("mixed", "peers"))
    )
    return {
        "scores": scores,
        "counts": dict(counters),
        "boards_with": boards,
        "gate": gate,
        "upper_95_change_probability_if_zero": 1 - math.pow(0.05, 1 / len(rows))
        if not full["changed_traces"]
        else None,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("lock", "run", "check", "replay"))
    cli.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    cli.add_argument("--workers", type=int, default=2)
    opts = cli.parse_args()
    lock = HERE / "freeze.json"
    if opts.mode == "lock":
        assert not lock.exists()
        schedule = {
            stage: ROADS["PANEL"]["schedule"](domain, count)
            for stage, domain, count in (("screen", 811355, 32), ("confirmation", 811356, 64))
        }
        fresh = {r["layout"] for m in schedule.values() for r in m}
        prev = {
            r["layout"]
            for name in ("freeze.json", "funding-freeze.json")
            for rows in json.loads((OLD / name).read_bytes())["schedule"].values()
            for r in rows
        }
        assert len(fresh) == 96 and not fresh & prev
        dump(lock, {"inputs": inputs(), "schedule": schedule})
        return
    pin = json.loads(lock.read_bytes())
    assert pin["inputs"] == inputs()
    sets = pin["schedule"]
    if opts.stage == "confirmation":
        assert summarize(ROADS["read_rows"](HERE / "screen-games.jsonl.gz"))["gate"]
    slots = sets[opts.stage]
    path = HERE / (opts.stage + "-games.jsonl.gz")
    target = HERE / (opts.stage + "-summary.json")
    if opts.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(opts.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for row in pool.map(compare, slots):
                rows.append(row)
                if len(rows) % 8 == 0:
                    print("Completed", len(rows), "of", len(slots), flush=True)
        ROADS["write_rows"](path, rows)
    rows = ROADS["read_rows"](path)
    assert all(all(r[k] == s[k] for k in ROADS["SLOT"]) for r, s in zip(rows, slots, strict=True))
    summary = summarize(rows)
    summary["rows_sha256"] = sha(b"".join(encode(r) + b"\n" for r in rows))
    if opts.mode == "run":
        dump(target, summary)
    else:
        assert json.loads(target.read_bytes()) == summary
    if opts.mode == "replay":
        for field in ("peers", "mixed"):
            selected = next(
                (r for r in rows if r["field"] == field and r["decision"]),
                next(r for r in rows if r["field"] == field),
            )
            assert encode(compare({k: selected[k] for k in ROADS["SLOT"]})) == encode(selected)
    print(summary["scores"]["all"], summary["counts"], flush=True)


if __name__ == "__main__":
    main()
