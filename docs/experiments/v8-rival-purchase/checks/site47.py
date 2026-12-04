"""Replay the registered port race and apply the general candidate from its historical root."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SPEND = HERE.parents[1] / "v8-destination-race/spending"
sys.path.insert(0, str(SPEND))
from repair import ARENA, CORE

FIXTURE = ROOT / "tests/fixtures/rival_purchase_port_offer.json.gz"


def inputs():
    first = next(
        r
        for r in ARENA.read_rows(SPEND / "repair-screen-games.jsonl.gz")
        if r["board"] == 811385051
    )
    return [first, *ARENA.read_rows(SPEND / "repair-futures-games.jsonl.gz")]


def extract():
    row = inputs()[0]
    slot = {k: row[k] for k in ARENA.SLOT}
    found = []

    class Observe(PlannerPolicy):
        def __init__(self):
            super().__init__()
            self.stats = {}
            self.decisions = []

        def act(self, view):
            move = super().act(view)
            if (
                view.context.turn_number == 48
                and view.context.offer
                and view.context.offer.proposer == 2
                and move.kind == "ACCEPT_TRADE"
            ):
                found.append(observation_to_dict(view))
            return move

    raw, _, _ = ARENA.game(slot, Observe())
    assert ARENA.result(raw) == row["stock"] and len(found) == 1
    return found[0]


def one(job):
    from colonist_rl.planner.rival_response import RivalResponsePlanner

    index, row = job
    slot = {k: row[k] for k in ARENA.SLOT}
    root = row["root"]
    version = root["version"]
    suffix = (version, ARENA.ARENA["_key"](811387, slot["board"], index)) if index else None

    class AtRoot(RivalResponsePlanner):
        # The archived harness asserts its old display label and empty intervention list.
        # Its native move stream is checked independently below.
        def __init__(self, flags):
            super().__init__(trade_responses=flags[0], road_decisions=flags[1])
            self.trade_identity = PlannerPolicy().trade_identity
            self.notes = []
            self.stats = {}
            self.decisions = []

        def act(self, view):
            if view.context.version < version:
                return PlannerPolicy.act(self, view)
            move = super().act(view)
            if self.last_change:
                self.notes.append(self.last_change)
            return move

        def propose(self, view):
            if view.context.version < version:
                return PlannerPolicy.propose(self, view)
            offer = super().propose(view)
            if self.last_change:
                self.notes.append(self.last_change)
            return offer

    board = ARENA.ARENA["corrected_game"]().reset(slot["board"]).board
    result = {}
    baseline, events, records = ARENA.game(slot, PlannerPolicy(), suffix, native_stock=True)
    assert ARENA.result(baseline) == row["stock"]
    for mode, flags in (
        ("stock", None),
        ("trades", (True, False)),
        ("roads", (False, True)),
        ("combined", (True, True)),
    ):
        if flags is None:
            raw, ev, sites, notes = baseline, events, records, []
        else:
            actor = AtRoot(flags)
            raw, ev, sites = ARENA.game(slot, actor, suffix)
            notes = actor.notes
            assert raw["deck"] == baseline["deck"]
            assert all(a == b for a, b in zip(raw["rolls"], baseline["rolls"]))
            assert [e for e in ev if e[0] < version] == [e for e in events if e[0] < version]
        result[mode] = {
            "end": ARENA.result(raw),
            "first47": CORE["first_event"](sites, slot, root, 47, board),
            "first12": CORE["first_event"](sites, slot, root, 12, board),
            "changes": notes,
            "native_trade_response": [
                e
                for e in ev
                if e[1:4] == [48, slot["seat"], "act"]
                and e[4]["kind"] in ("REJECT_TRADE", "ACCEPT_TRADE")
            ],
        }
    return {"board": slot["board"], "seat": slot["seat"], "future": index, "branches": result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("capture", "run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    if args.mode == "capture":
        FIXTURE.write_bytes(gzip.compress(ARENA.encode(extract()), mtime=0))
        return
    assert ARENA.encode(extract()) == gzip.decompress(FIXTURE.read_bytes())
    path = HERE / "site47.json"
    if args.mode == "check":
        games = json.loads(path.read_bytes())
        assert all(
            r["branches"]["stock"]["end"] == e["stock"]
            for r, e in zip(games, inputs(), strict=True)
        )
        return
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        games = list(pool.map(one, enumerate(inputs())))
    if args.mode == "run":
        ARENA.dump(path, games)
    assert ARENA.encode(games) == ARENA.encode(json.loads(path.read_bytes()))
    print(
        [
            [r["branches"][m]["end"]["winner"] for m in ("stock", "trades", "roads", "combined")]
            for r in games
        ],
        flush=True,
    )


if __name__ == "__main__":
    main()
