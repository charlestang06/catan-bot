"""Paired full games, linked exact decision roots, independent suffixes and scoring."""

import argparse
import gzip
import hashlib
import json
import random
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from actor import Strategic

from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
PANEL = runpy.run_path(str(HERE.parent / "panel.py"))
ARENA = PANEL["ARENA"]
DOMAINS = {"screen": (811210, 96), "confirmation": (811211, 128)}
ARMS = ("robber", "trade")


def pack(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def dig(data):
    return hashlib.sha256(data).hexdigest()


def freeze():
    paths = [HERE / f for f in ("race.py", "actor.py", "PROTOCOL.md", "study.py")]
    return {
        "baseline_commit": "524225b9562ed455abbfb55212f58900e4c7f3d9",
        "game_sources_and_lock": ARENA["_source_digest"](),
        "arena": dig((HERE.parents[1] / "v8-expansion-choice/arena.py").read_bytes()),
        "specialists": dig(ARENA["PANEL"].read_bytes()),
        "schedule_helper": dig((HERE.parent / "panel.py").read_bytes()),
        "code": {p.name: dig(p.read_bytes()) for p in paths},
        "schedules": {stage: PANEL["schedule"](*pair) for stage, pair in DOMAINS.items()},
    }


def play(slot, arm, suffix=None):
    decisions = []
    counts = Counter()
    stock = ARENA["PlannerPolicy"]
    constructed = 0

    def make():
        nonlocal constructed, decisions, counts
        constructed += 1
        if constructed == 1 and arm != "stock":
            ret = Strategic(arm)
            decisions, counts = ret.decisions, ret.counts
            return ret
        return stock()

    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    tape = ARENA["ChanceTape"]

    class ForkTape(tape):
        def step(self, driver, view, action):
            if suffix is not None and view.context.version >= suffix[0]:
                self.seed = suffix[1]
            return super().step(driver, view, action)

    run = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": stub}),
        patch.dict(run.__globals__, {"PlannerPolicy": make, "ChanceTape": ForkTape}),
    ):
        raw, events = run(slot, "stock")
    assert len(decisions) <= 1
    return raw, events, {"root": decisions[0] if decisions else None, "counts": dict(counts)}


def effect(events, root):
    v = root["version"]
    if root["origin"] == "outgoing":
        offer = next((e for e in events if e[0] == v and e[3] == "offer"), None)
        if not offer:
            return "no_offer"
        v += 1
    if root["origin"] == "robber":
        return None
    act = next(e for e in events if e[0] == v and e[3] == "act")
    assert act[4]["kind"] in ("ACCEPT_TRADE", "REJECT_TRADE")
    return act[4]["kind"]


def compact(raw):
    return {k: raw[k] for k in ("winner", "turn", "points", "trace", "deck", "offers", "accepted")}


def match(job):
    slot, arms = job
    stock, events, _ = play(slot, "stock")
    result = {**slot, "stock": compact(stock), "arms": {}}
    for arm in arms:
        raw, changed, root = play(slot, arm)
        assert raw["deck"] == stock["deck"] and all(
            a == b for a, b in zip(raw["rolls"], stock["rolls"])
        )
        decision = root["root"]
        divergence = next(((a, b) for a, b in zip(events, changed) if a != b), None)
        if decision:
            assert divergence and divergence[0][:2] == divergence[1][:2] == [
                decision["version"],
                decision["turn"],
            ]
            root["stock_response"] = effect(events, decision)
            root["alternate_response"] = effect(changed, decision)
        else:
            assert events == changed and raw == stock
        result["arms"][arm] = {**compact(raw), **root}
    return result


def summarize(rows, arms):
    out = {}
    for arm in arms:
        out[arm] = {}
        for f in ("all", "peers", "mixed"):
            counts = Counter()
            cells = {}
            menu = Counter()
            replies = Counter()
            sources = Counter()
            for r in rows:
                if f not in ("all", r["field"]):
                    continue
                s, b = r["seat"], r["stock"]
                a = r["arms"][arm]
                w, bw = a["winner"] == s, b["winner"] == s
                counts.update(
                    {
                        "boards": 1,
                        "stock_wins": bw,
                        "arm_wins": w,
                        "gained": w and not bw,
                        "lost": bw and not w,
                    }
                )
                cells.setdefault((s, r["field"]), []).append(int(w) - int(bw))
                menu.update(a["counts"])
                if root := a["root"]:
                    counts["changed"] += 1
                    sources[root["origin"]] += 1
                    if a["stock_response"] is not None:
                        replies[a["stock_response"] + " to " + a["alternate_response"]] += 1
            rng = random.Random(90707)
            draws = sorted(
                100 * sum(sum(rng.choices(c, k=len(c))) for c in cells.values()) / counts["boards"]
                for _ in range(6000)
            )
            out[arm][f] = {
                "counts": counts,
                "origins": sources,
                "trade_responses": replies,
                "eligible_menus": menu,
                "delta_pp": 100 * (counts["gained"] - counts["lost"]) / counts["boards"],
                "ci95_pp": [draws[149], draws[5849]],
            }
    return out


def advanced(s):
    return [
        a
        for a in ARMS
        if s[a]["all"]["counts"]["gained"] - s[a]["all"]["counts"]["lost"] >= 3
        and s[a]["all"]["counts"].get("changed", 0) >= 8
        and all(s[a][f]["delta_pp"] >= 0 for f in ("peers", "mixed"))
    ]


def fork(job):
    slot, arm, version, repeat = job
    suffix = version, ARENA["_key"](slot["chance"], 811219, repeat)
    raw, events, _ = play(slot, "stock", suffix)
    alt, changed, d = play(slot, arm, suffix)
    assert d["root"] and d["root"]["version"] == version
    a, b = next((a, b) for a, b in zip(events, changed) if a != b)
    assert a[:2] == b[:2] == [version, d["root"]["turn"]]
    assert raw["deck"] == alt["deck"] and all(a == b for a, b in zip(raw["rolls"], alt["rolls"]))
    return {
        "board": slot["board"],
        "seat": slot["seat"],
        "arm": arm,
        "version": version,
        "repeat": repeat,
        "stock": compact(raw),
        "alternative": compact(alt),
        "stock_response": effect(events, d["root"]),
        "alternative_response": effect(changed, d["root"]),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("freeze", "run", "score", "forks", "smoke"))
    p.add_argument("--stage", choices=DOMAINS, default="screen")
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    lock = HERE / "freeze.json"
    if args.mode == "freeze":
        assert not lock.exists()
        lock.write_text(json.dumps(freeze(), indent=2) + "\n")
        return
    if args.mode == "smoke":
        print(pack(match((PANEL["schedule"](811218, 8)[0], ARMS)))[:800])
        return
    fixed = json.loads(lock.read_text())
    assert all(dig((HERE / k).read_bytes()) == v for k, v in fixed["code"].items())
    assert fixed["game_sources_and_lock"] == ARENA["_source_digest"]()
    assert fixed["arena"] == dig((HERE.parents[1] / "v8-expansion-choice/arena.py").read_bytes())
    assert fixed["specialists"] == dig(ARENA["PANEL"].read_bytes())
    assert fixed["schedule_helper"] == dig((HERE.parent / "panel.py").read_bytes())
    slots = fixed["schedules"][args.stage]
    arms = (
        ARMS
        if args.stage == "screen"
        else advanced(json.loads((HERE / "screen-summary.json").read_text())["panels"])
    )
    assert arms
    dest = HERE / (args.stage + "-games.jsonl.gz")
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = []
            for r in pool.map(match, ((s, arms) for s in slots)):
                rows.append(r)
                if len(rows) % 8 == 0:
                    print("finished", len(rows), len(slots), flush=True)
        raw = b"".join(pack(r) + b"\n" for r in rows)
        dest.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(dest.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
    assert [r["layout"] for r in rows] == [s["layout"] for s in slots]
    if args.mode == "forks":
        jobs = []
        for arm in arms:
            for origin in ("robber",) if arm == "robber" else ("incoming", "outgoing"):
                group = [
                    (r, s)
                    for r, s in zip(rows, slots, strict=True)
                    if r["arms"][arm]["root"] and r["arms"][arm]["root"]["origin"] == origin
                ]
                for r, s in group[:2]:
                    jobs.extend(
                        (s, arm, r["arms"][arm]["root"]["version"], repeat) for repeat in range(2)
                    )
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = list(pool.map(fork, jobs))
        (HERE / (args.stage + "-suffixes.json")).write_text(json.dumps(data, indent=2) + "\n")
        return
    report = {"journal_sha256": dig(raw), "panels": summarize(rows, arms)}
    dest = HERE / (args.stage + "-summary.json")
    if args.mode == "run":
        dest.write_text(json.dumps(report, indent=2) + "\n")
    else:
        assert json.loads(pack(report)) == json.loads(dest.read_text())
    print(json.dumps(report["panels"]))


if __name__ == "__main__":
    main()
