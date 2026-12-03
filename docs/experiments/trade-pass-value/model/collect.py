"""Collect ordinary learned trade proposals and matched terminal send/pass outcomes."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import gzip
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from time import monotonic

HERE = Path(__file__).resolve().parent
PASS_STUDY = HERE.parent
PARENT = PASS_STUDY.parent / "trade-build-value"
sys.path.insert(0, str(PASS_STUDY / "gameplay"))
from coupling import install_coupling
from pass_model import features

spec = spec_from_file_location("build_value_intervention", PARENT / "intervention/study.py")
intervention = module_from_spec(spec)
spec.loader.exec_module(intervention)
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game
from continuations import check_choice, encode, layout_hash, offer_window, seed
from trial import Table, offer_dict, terms

NAMESPACE = 199103981
CACHE = PASS_STUDY.parents[2] / "runs/trade-pass-value/model"
PROTOCOL = json.loads((HERE / "protocol.json").read_text())


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_job(board, seat, tapes=4):
    roles = ["planner"] * 3 if board % 2 == 0 else ["planner", "ore_wheat_sheep", "port"]
    rotation = (board + seat) % 3
    return {"board": board, "seat": seat, "clockwise": roles[rotation:] + roles[:rotation],
            "layout": layout_hash(corrected_game(cache_observations=True).reset(board).board),
            "chance": seed(NAMESPACE, board, seat, "prefix"),
            "future_tapes": [seed(NAMESPACE, board, seat, "future", index) for index in range(tapes)]}


def selection(job):
    """Follow one learned game and keep a uniform hash-selected opportunity from each observed stratum."""
    board, seat = job["board"], job["seat"]
    intervention.reference.BOARDS["boards"][str(board)] = {"layout": job["layout"]}
    table = Table(board, job, ("learned", "full"))
    counts = {"agree": 0, "disagree": 0}
    choices = {}
    while True:
        view = table.env.observe()
        actor, turn = view.player_id, view.context.turn_number
        if actor == seat:
            for policy in table.active.values():
                policy.forecast_tracker.observe(view)
        if offer_window(view) and (turn, actor) not in table.seen:
            table.seen.add((turn, actor))
            incumbent = prefix = None
            if actor == seat:
                offers, incumbent, prefix = table.focal_window(view)
                offer = offers["learned"]
                if incumbent is None and offer is not None:
                    assert offers["full"] is not None
                    stratum = "agree" if terms(offer) == terms(offers["full"]) else "disagree"
                    counts[stratum] += 1
                    priority = seed(NAMESPACE + 1, board, seat, turn, stratum)
                    if stratum not in choices or priority < choices[stratum][0]:
                        choices[stratum] = (priority, table.fork(), offers, prefix, counts[stratum])
            else:
                offer = propose_goal_trade(view) if actor in table.specialists else table.ordinary[actor].propose(view)
            if offer:
                table.dispatch(view, check_choice(view, offer), incumbent, prefix)
                continue
        result = table.play_action(view)
        if result.terminated or result.truncated:
            assert result.terminated and not result.truncated and result.winner is not None
            return counts, choices, result.winner


def collect(job):
    """Run one complete assignment; all outputs are actor-visible root features or subsequent outcomes."""
    install_coupling()
    counts, choices, trajectory_winner = selection(job)
    roots = []
    for stratum, (priority, table, offers, prefix, ordinal) in sorted(choices.items()):
        view = intervention.initial_view(table)
        offer = offers["learned"]
        root = {"turn": view.context.turn_number, "trace": table.history.hexdigest(),
                "view_sha256": intervention.sha(asdict(view)), "view": observation_to_dict(view),
                "offer": offer_dict(offer), "championship_offer": offer_dict(offers["full"]),
                "stratum": stratum, "priority": priority, "ordinal_in_stratum": ordinal,
                "sampling_weight": counts[stratum], "features": features(view, offer), "tapes": []}
        for tape_seed in job["future_tapes"]:
            results = {}
            rolls = []
            for name, arm in (("send", "learned"), ("pass", "abstain")):
                result = intervention.continuation(table, root, offers, prefix, tape_seed, arm)
                rolls.append(dict(result.pop("rolls")))
                results[name] = result
            common = rolls[0].keys() & rolls[1].keys()
            assert all(rolls[0][turn] == rolls[1][turn] for turn in common)
            root["tapes"].append({"seed": tape_seed, "common_rolls": len(common), **results})
        assert len(set(t["send"]["accepted"] for t in root["tapes"])) == 1
        roots.append(root)
    return {"board": job["board"], "seat": job["seat"], "job": job, "prefix_winner": trajectory_winner,
            "eligible_counts": counts, "roots": roots}


def lock():
    first, last = PROTOCOL["development_boards"]
    jobs = [make_job(board, (i // 2 + i % 2) % 4) for i, board in enumerate(range(first, last + 1))]
    old = set(intervention.reference.BOARDS["boards"])
    assert all(str(job["board"]) not in old for job in jobs)
    old_layouts = {item["layout"] for item in intervention.reference.BOARDS["boards"].values()}
    assert len({job["layout"] for job in jobs} - old_layouts) == len(jobs)
    files = [HERE / name for name in ("protocol.json", "collect.py", "fit.py", "pass_model.py")]
    files.extend([PASS_STUDY / "gameplay/coupling.py", PARENT / "intervention/study.py",
                  PARENT / "gameplay/inference-lock.json"])
    return {"sources": {str(p.relative_to(PASS_STUDY.parent)): file_hash(p) for p in files},
            "engine_and_v5": intervention.identity(), "smoke": make_job(PROTOCOL["smoke_board"], 0, tapes=2),
            "jobs": jobs}


def run_job(args):
    job, plan_hash = args
    output = CACHE / plan_hash / f"{job['board']}-{job['seat']}.json.gz"
    if output.exists():
        with gzip.open(output, "rt") as stream:
            row = json.load(stream)
        assert row["job"] == job
    else:
        row = collect(job)
        output.parent.mkdir(parents=True, exist_ok=True)
        intervention.write_gzip(output, [row])
    return row


def write_rows(path, records):
    intervention.write_gzip(path, records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["freeze", "smoke", "development"])
    parser.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    args = parser.parse_args()
    manifest = HERE / "boards.json"
    frozen = lock()
    if args.command == "freeze" and not manifest.exists():
        intervention.write_json(manifest, frozen)
    assert json.loads(manifest.read_text()) == frozen
    if args.command == "freeze":
        return
    smoke = HERE / "smoke.jsonl.gz"
    if args.command == "smoke":
        row = collect(frozen["smoke"])
        write_rows(smoke, [row])
        print("excluded smoke", row["eligible_counts"], flush=True)
        return
    assert smoke.exists()
    started = monotonic()
    jobs = [(job, file_hash(manifest)) for job in frozen["jobs"]]
    rows = []
    with ProcessPoolExecutor(args.workers) as executor:
        for row in executor.map(run_job, jobs):
            rows.append(row)
            if len(rows) % 12 == 0 or len(rows) == 1:
                print(len(rows), "boards", sum(len(r["roots"]) for r in rows), "roots",
                      round(monotonic() - started, 1), "seconds", flush=True)
    write_rows(HERE / "development.jsonl.gz", rows)


if __name__ == "__main__":
    main()
