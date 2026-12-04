"""Pinned four-player arena and seat-balanced assignments for rival-purchase evaluation."""

import argparse
import gzip
import json
import runpy
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
ROOT = EXP.parents[1]
REV = "89209e3d"
PANEL = runpy.run_path(str(EXP / "v8-strategic-continuations/panel.py"))
ARENA = PANEL["ARENA"]
encode, sha, dump = (ARENA[k] for k in ("encode", "sha", "dump"))
DOMAINS = {"screen": 811410, "confirmation": 811411}


def read(file):
    return json.loads(file.read_bytes())


def read_rows(file):
    with gzip.open(file) as stream:
        return list(map(json.loads, stream))


def write_rows(file, rows):
    data = b"".join(encode(r) + b"\n" for r in rows)
    file.write_bytes(gzip.compress(data, mtime=0))
    return sha(data)


def release():
    assert subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT
    ) == subprocess.check_output(["git", "rev-parse", REV], cwd=ROOT), (
        f"Run in a detached checkout of {REV}"
    )
    assert not subprocess.check_output(
        ["git", "diff", REV, "--", "src", "tools", "uv.lock"], cwd=ROOT
    ), "Native gameplay differs from the registered release"
    assert Path(sys.modules[PlannerPolicy.__module__].__file__).resolve().is_relative_to(ROOT)


def schedules():
    prior = runpy.run_path(str(EXP / "v8-road-continuations/audit.py"))["previous_layouts"]
    with patch.dict(prior.__globals__, {"PRIOR": REV}):
        earlier = prior()
    slots = {name: PANEL["schedule"](domain, 96) for name, domain in DOMAINS.items()}
    all_slots = [s for group in slots.values() for s in group]
    layouts = {s["layout"] for s in all_slots}
    assert len({s["chance"] for s in all_slots}) == len(layouts) == 192
    assert not layouts & earlier
    return {"release": REV, "verified_prior_layouts": len(earlier), "schedule": slots}


def parallel(func, tasks, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        rows = []
        for row in pool.map(func, tasks):
            rows.append(row)
            if len(rows) % 16 == 0:
                print(len(rows), "/", len(tasks), flush=True)
    return rows


def native_game(slot, *, actor=None):
    """Play native v8 from either builder, using the current release's own trading identity."""
    focal = PlannerPolicy() if actor is None else actor
    seat = slot["seat"]
    driver = ARENA["new_match"](slot["board"], seat, "heuristics")
    assert ARENA["layout"](driver.view.board) == slot["layout"]
    assert driver.planner_trade_timing == "single"
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (slot["board"] + seat) % 3
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = (
            PlannerPolicy() if role == "v8" else ARENA["Specialist"](role, slot["chance"])
        )
    tape = ARENA["ChanceTape"](slot["chance"], driver, reuse_observations=True)
    deck = sha(encode(driver.env.game.state.development_listdeck))
    events = []
    changes = []

    def record():
        if actor is None:
            return
        if actor.last_change is not None and sum(actor.changes.values()) > len(changes):
            changes.append(dict(actor.last_change))
        assert sum(actor.changes.values()) == len(changes)

    for _ in range(5000):
        before = driver.view
        driver.maybe_offer(focal_policy=focal)
        record()
        view = driver.view
        if before.context.version != view.context.version:
            offer = view.context.offer
            assert ARENA["validate_trade_offer"](offer, before, before.context)
            assert view.player_id == offer.recipient
            events.append(
                [
                    before.context.version,
                    before.context.turn_number,
                    offer.proposer,
                    "offer",
                    asdict(offer),
                ]
            )
        move = focal.act(view) if view.player_id == seat else driver.opponent_action()
        record()
        assert any(move is legal for legal in view.legal_actions)
        if view.context.offer is not None:
            assert move.offer_id == view.context.offer.offer_id
        events.append(
            [view.context.version, view.context.turn_number, view.player_id, "act", asdict(move)]
        )
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            points = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert result.terminated and not result.truncated
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            return {
                "end": {
                    "winner": result.winner,
                    "turn": view.context.turn_number,
                    "points": points,
                    "trace": sha(encode(events)),
                    "deck": deck,
                },
                "rolls": tape.rolls,
                "events": events,
                "changes": changes,
            }
    raise ValueError("Game did not resolve")


def stock(slot):
    return {**slot, **native_game(slot)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("assign", "stock"))
    p.add_argument("--stage", choices=tuple(DOMAINS), default="screen")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    release()
    path = HERE / "assignments.json"
    if args.mode == "assign":
        data = schedules()
        if path.exists():
            assert read(path) == data
        else:
            dump(path, data)
        print("Registered", sha(path.read_bytes()), flush=True)
        return
    if args.stage == "confirmation":
        assert read(HERE / "screen-summary.json")["advance_combined"]
    slots = read(path)["schedule"][args.stage]
    rows = parallel(stock, slots, args.workers)
    write_rows(HERE / (args.stage + "-stock.jsonl.gz"), rows)
    print("Completed", len(rows), "stock games", flush=True)


if __name__ == "__main__":
    main()
