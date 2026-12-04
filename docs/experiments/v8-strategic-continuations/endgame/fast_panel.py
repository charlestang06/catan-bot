"""Resume the frozen paired panel by sharing identical prefixes on unchanged boards."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from actor import Strategic
from race import offer_choices
from study import (
    ARENA,
    ARMS,
    HERE,
    PANEL,
    advanced,
    compact,
    dig,
    effect,
    match,
    pack,
    play,
    summarize,
)

from tools.fast_paired_study import _configure_worker, _single_thread_environment


def paired(job):
    slot, arms = job
    shadows = {arm: Strategic(arm, apply=False) for arm in arms}

    class Shadow(ARENA["PlannerPolicy"]):
        def __init__(self, tag):
            super().__init__()
            self.decisions = []
            self.counts = Counter()

        def act(self, v):
            stock = super().act(v)
            if "robber" in shadows and stock.kind == "MOVE_ROBBER" and len(v.legal_actions) > 1:
                shadows["robber"].select(
                    v, stock, [a for a in v.legal_actions if a.kind == "MOVE_ROBBER"], "robber"
                )
            if "trade" in shadows and v.context.offer and len(v.legal_actions) > 1:
                shadows["trade"].select(v, stock, v.legal_actions, "incoming")
            return stock

        def propose(self, v):
            stock = super().propose(v)
            if "trade" in shadows and stock is not None:
                shadows["trade"].select(v, stock, list(offer_choices(v, stock)), "outgoing")
            return stock

    with patch.dict(play.__globals__, {"Strategic": Shadow}):
        stock, events, _ = play(slot, "robber")
    result = {**slot, "stock": compact(stock), "arms": {}}
    for arm in arms:
        shadow = shadows[arm]
        if not shadow.decisions:
            result["arms"][arm] = {**compact(stock), "root": None, "counts": dict(shadow.counts)}
            continue
        raw, changed, root = play(slot, arm)
        assert pack(root["root"]) == pack(shadow.decisions[0])
        assert stock["deck"] == raw["deck"] and all(
            a == b for a, b in zip(stock["rolls"], raw["rolls"])
        )
        a, b = next((a, b) for a, b in zip(events, changed) if a != b)
        assert a[:2] == b[:2] == [root["root"]["version"], root["root"]["turn"]]
        root["stock_response"] = effect(events, root["root"])
        root["alternate_response"] = effect(changed, root["root"])
        result["arms"][arm] = {**compact(raw), **root}
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "verify"))
    p.add_argument("--stage", choices=("screen", "confirmation"), default="screen")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--cache", type=Path, required=True)
    args = p.parse_args()
    fixed = json.loads((HERE / "freeze.json").read_text())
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
    if args.mode == "verify":
        probe = PANEL["schedule"](811218, 8)[0]
        assert pack(paired((probe, arms))) == pack(match((probe, arms)))
        return
    args.cache.mkdir(parents=True, exist_ok=True)
    tag = dig((HERE / "freeze.json").read_bytes())[:12]

    def checkpoint(slot):
        return args.cache / f"{tag}-{slot['board']}.json"

    pending = [(s, arms) for s in slots if not checkpoint(s).exists()]
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        for i, r in enumerate(pool.map(paired, pending), 1):
            checkpoint(r).write_bytes(pack(r))
            print("finished", len(slots) - len(pending) + i, len(slots), flush=True)
    rows = [json.loads(checkpoint(s).read_bytes()) for s in slots]
    raw = b"".join(pack(r) + b"\n" for r in rows)
    (HERE / (args.stage + "-games.jsonl.gz")).write_bytes(gzip.compress(raw, mtime=0))
    result = {"journal_sha256": dig(raw), "panels": summarize(rows, arms)}
    (HERE / (args.stage + "-summary.json")).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["panels"]))


if __name__ == "__main__":
    main()
