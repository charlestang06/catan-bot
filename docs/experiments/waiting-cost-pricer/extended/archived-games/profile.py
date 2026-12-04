"""Reconstruct each historical menu and check chosen branches against integrated play."""

import argparse
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.adapters.observation_io import observation_to_dict
from tools.fast_paired_study import _configure_worker

HERE = Path(__file__).resolve().parent
RELEASE = HERE.parents[1] / "arena"
ORIGINAL = HERE.parents[2] / "v8-conditional-settlement/arena"
HASHES = {
    "screen": "ac8f99711eb13483c97242bb6d39bbee6c3f638895f97f1b3756390d7bf34d28",
    "confirmation": "5e9632138bb42cc99fa658dcfc404fcd7b2494bd21416f3bbb29694e2ae82180",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_runner():
    spec = importlib.util.spec_from_file_location("waiting_cost_archive_runner", RELEASE / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load_runner()
original, arena = release.previous, release.arena


def inputs():
    target = (RELEASE / "freeze.json").read_bytes()
    assert digest(target) == "32c8111a40691a1edc97b61aa6b7705cb3c42f41a941f0870540a36368dfe9b9"
    frozen = json.loads(target)
    assert release.sources() == frozen["sources"]
    old = (ORIGINAL / "freeze.json").read_bytes()
    assert digest(old) == "caed6a7ceef6c3bb03378ace3f9210534dd0a1501b99e5da3dfe361dc2926785"
    stages = json.loads(old)["stages"]
    seen = {r["layout"] for schedule in frozen["stages"].values() for r in schedule}
    rows = []
    for stage, checksum in HASHES.items():
        contents = (ORIGINAL / f"{stage}-games.jsonl.gz").read_bytes()
        assert digest(contents) == checksum
        unpacked = gzip.decompress(contents)
        report = json.loads((ORIGINAL / f"{stage}-summary.json").read_bytes())
        assert report["journal_sha256"] == digest(unpacked) and report["freeze_sha256"] == digest(
            old
        )
        originals = list(map(json.loads, unpacked.splitlines()))
        original.verify(originals, stages[stage])
        for row in originals:
            assert row["layout"] not in seen
            seen.add(row["layout"])
            rows.append({**row, "stage": stage})
    assert len(rows) == 768 and len({r["board"] for r in rows}) == len(rows)
    return rows


def slot(row):
    return {k: row[k] for k in ("board", "seat", "field", "chance", "layout")}


class MenuReached(Exception):
    """Stop after the integrated agent produces the choice from its real game history."""


class ObserveMenu(release.PricedRecorder):
    def __init__(self, historical, stop):
        super().__init__()
        self.row = historical
        self.stop = stop
        self.captured = None
        self.purchases_before = []
        self.tape = None

    def act(self, view):
        move = self.policy.act(view)
        decision = self.policy.waiting_cost_decision
        if decision is None:
            if (
                view.context.kind == "PLAY_TURN"
                and not view.context.free_roads
                and move.kind in arena.PURCHASES
            ):
                self.purchases_before.append([view.context.turn_number, move.kind, move.target])
            return move
        if self.captured:
            return move
        old = self.row["opportunity"]
        assert old and decision["price"] is not None
        for key in old.keys() - {"forecast", "selected"}:
            assert old[key] == decision[key], (self.row["board"], key)
        target = decision["stock"]["target"]
        prefix = [*self.purchases_before, [view.context.turn_number, "BUILD_SETTLEMENT", target]]
        assert prefix == self.row["stock"]["purchases"][: len(prefix)]
        assert arena.encode(self.tape.rolls) == arena.encode(
            self.row["stock"]["rolls"][: len(self.tape.rolls)]
        )
        assert old["forecast"] == original.policies().forecast(view, target)
        for historic in self.row["first_divergence"]:
            assert historic[:4] == [
                view.context.version,
                view.context.turn_number,
                view.player_id,
                "act",
            ]
            assert any(
                arena.encode(asdict(a)) == arena.encode(historic[4]) for a in view.legal_actions
            )
        side = int(release.buys_card(decision))
        assert arena.encode(asdict(move)) == arena.encode(self.row["first_divergence"][side][4])
        assert any(a is move for a in view.legal_actions)
        self.captured = {
            "board": self.row["board"],
            "observation_sha256": digest(arena.encode(observation_to_dict(view))),
            "legal_actions": len(view.legal_actions),
            "decision": decision,
        }
        if self.stop:
            raise MenuReached
        return move


def play(row, stop):
    observer = ObserveMenu(row, stop)
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: observer
    native_tape = arena.ChanceTape

    def track_tape(seed, driver, **kwargs):
        observer.tape = native_tape(seed, driver, **kwargs)
        assert seed == row["chance"]
        assert (
            digest(arena.encode(driver.env.game.state.development_listdeck)) == row["stock"]["deck"]
        )
        return observer.tape

    try:
        with (
            patch.dict(sys.modules, {"candidate": shim}),
            patch.object(arena, "ChanceTape", track_tape),
        ):
            game, _ = arena.run_game(slot(row), "challenger")
    except MenuReached:
        assert stop and observer.captured
        return observer.captured
    assert not stop and bool(observer.captured) == bool(row["opportunity"])
    decision = observer.policy.waiting_cost_decision
    arm = "unconditional" if release.buys_card(decision) else "stock"
    assert arena.encode({k: game[k] for k in row["stock"]}) == arena.encode(
        {k: row[arm][k] for k in row["stock"]}
    )
    assert observer.captured is None or observer.captured["decision"] == decision
    return observer.captured


def stage_path(stage):
    return HERE / f"{stage}-menus.jsonl.gz"


def collect(rows, stage):
    source = [r for r in rows if r["stage"] == stage and r["opportunity"]]
    estimates = []
    for i, row in enumerate(source, 1):
        estimates.append(play(row, stop=True))
        if i % 16 == 0:
            print(f"{stage}: {i}/{len(source)} menus", flush=True)
    stage_path(stage).write_bytes(
        gzip.compress(b"".join(arena.encode(r) + b"\n" for r in estimates), mtime=0)
    )
    print(f"{stage}: saved {len(source)} quotes", flush=True)


def attach(rows):
    saved = {}
    for stage in HASHES:
        quotes = list(map(json.loads, gzip.decompress(stage_path(stage).read_bytes()).splitlines()))
        expected = [r["board"] for r in rows if r["stage"] == stage and r["opportunity"]]
        assert [q["board"] for q in quotes] == expected
        saved.update({q["board"]: q for q in quotes})
    assert len(saved) == sum(bool(r["opportunity"]) for r in rows) == 338
    for r in rows:
        capture = saved.get(r["board"])
        buy = bool(capture and release.buys_card(capture["decision"]))
        r.update(buy=buy, capture=capture, priced=r["unconditional" if buy else "stock"])
    return rows


def replay_receipts(rows, *, run):
    seen, audit = set(), []
    for r in rows:
        side = "buy" if r["buy"] else "settle" if r["opportunity"] else "ineligible"
        cell = (r["stage"], r["field"], r["seat"], side)
        if side == "buy" or cell not in seen:
            seen.add(cell)
            if run:
                assert arena.encode(play(r, stop=False)) == arena.encode(r["capture"])
            audit.append(
                {
                    "board": r["board"],
                    "stage": r["stage"],
                    "action": side,
                    "trace": r["priced"]["trace"],
                    "winner": r["priced"]["winner"],
                }
            )
            if run and len(audit) % 10 == 0:
                print(f"Verified {len(audit)} terminal traces", flush=True)
    return audit


def summarize(rows):
    panels = {}
    for name in ("all", "screen", "confirmation", *arena.FIELDS):
        group = [r for r in rows if name in ("all", r["stage"], r["field"])]
        paired = [{**r, "field": r["stage"] + "/" + r["field"]} for r in group]
        panels[name] = {
            "boards": len(group),
            "eligible": sum(bool(r["opportunity"]) for r in group),
            "card_choices": sum(r["buy"] for r in group),
            "wins": {
                arm: sum(r[arm]["winner"] == r["seat"] for r in group)
                for arm in ("stock", "unconditional", "selective", "priced")
            },
            "comparisons": {
                arm: original.paired_delta(paired, "priced", arm, 997789)
                for arm in ("stock", "unconditional", "selective")
            },
            "card_line_site_fates": Counter(r["if_card_site"]["status"] for r in group if r["buy"]),
        }
    return panels


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("roots", "finish", "verify"))
    parser.add_argument("--stage", choices=HASHES)
    args = parser.parse_args()
    _configure_worker()
    rows = inputs()
    if args.phase == "roots":
        if args.stage is None:
            parser.error("roots needs --stage")
        collect(rows, args.stage)
    else:
        rows = attach(rows)
        report = {
            "panels": summarize(rows),
            "menu_sha256": {s: digest(stage_path(s).read_bytes()) for s in HASHES},
        }
        path = HERE / "results.json"
        report["full_replays"] = replay_receipts(rows, run=args.phase == "finish")
        if args.phase == "finish":
            arena.dump(path, report)
        else:
            assert json.loads(path.read_bytes()) == report
            print(
                "Verified",
                len(rows),
                "boards and",
                len(report["full_replays"]),
                "full replay receipts",
            )
