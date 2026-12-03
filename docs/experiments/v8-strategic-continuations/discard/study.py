"""Run and verify the three-arm discard experiment on matched boards and futures."""

import argparse
import gzip
import json
import runpy
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np
from candidate import DiscardPolicy

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
PANEL = runpy.run_path(str(HERE.parent / "panel.py"))
ARENA = PANEL["ARENA"]
FORK = runpy.run_path(str(HERE.parents[1] / "v8-conditional-settlement/forks/study.py"))
ARMS = ("stock", "hand", "follow")
STAGES = {"screen": (811230, 96), "holdout": (811231, 128)}
SOURCE = ("PROTOCOL.md", "candidate.py", "study.py")
encode, sha = ARENA["encode"], ARENA["sha"]


def identity():
    return {name: sha((HERE / name).read_bytes()) for name in SOURCE}


def freeze():
    path = HERE / "freeze.json"
    if path.exists():
        raise ValueError("Schedule already frozen")
    schedules = {
        stage: PANEL["schedule"](domain, count) for stage, (domain, count) in STAGES.items()
    }
    layouts = [s["layout"] for slots in schedules.values() for s in slots]
    assert len(layouts) == len(set(layouts))
    data = {
        "files": identity(),
        "engine": ARENA["verify_engine_installation"](),
        "game_sources": ARENA["_source_digest"](),
        "schedules": schedules,
    }
    ARENA["dump"](path, data)


def one_game(slot, arm):
    focal = DiscardPolicy(arm)
    first = True

    def factory():
        nonlocal first
        if first:
            first = False
            return focal
        return PlannerPolicy()

    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict(sys.modules, {"candidate": stub}),
        patch.dict(run.__globals__, {"PlannerPolicy": factory}),
    ):
        end, events = run(slot, "stock")
    return end, events, focal.goal


def game_row(slot):
    stock, raw, goal = one_game(slot, "stock")
    results = {}
    for arm in ARMS:
        if arm == "stock" or goal is None:
            end, events, measured = stock, raw, goal
        else:
            end, events, measured = one_game(slot, arm)
            assert measured["version"] == goal["version"]
            assert measured["retained_goal"] == goal["retained_goal"]
            assert (measured["kind"], measured["target"]) == (goal["kind"], goal["target"])
        assert stock["deck"] == end["deck"] and all(
            a == b for a, b in zip(stock["rolls"], end["rolls"])
        )
        differences = next(([a, b] for a, b in zip(raw, events) if a != b), None)
        if differences:
            assert differences[0][0] >= goal["version"]
        results[arm] = {
            "winner": end["winner"],
            "points": end["points"],
            "trace": end["trace"],
            "deck": end["deck"],
            "rolls": end["rolls"],
            "turn": end["turn"],
            "goal": measured,
            "first_change": differences,
        }
    return {**slot, "arms": results}


def archive_case():
    prior = json.loads((HERE.parents[1] / "v8-mid-late-priorities/discard/result.json").read_text())
    entry = next(r for r in prior["boards"] if r["board"] == 999342031)
    slot = {k: entry[k] for k in ("board", "seat", "chance", "field", "layout")}
    row = game_row(slot)
    assert row["arms"]["stock"]["trace"] == entry["stock_trace"]
    return row


def summarize(rows):
    output = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field == "all" or r["field"] == field]
        entries = {}
        for arm in ARMS:
            gs = [r["arms"][arm]["goal"] for r in group if r["arms"][arm]["goal"]]
            entries[arm] = {
                "wins": sum(r["arms"][arm]["winner"] == r["seat"] for r in group),
                "mean_final_points": np.mean([r["arms"][arm]["points"][r["seat"]] for r in group]),
                "same_trace_as_stock": sum(
                    r["arms"][arm]["trace"] == r["arms"]["stock"]["trace"] for r in group
                ),
                "named": len(gs),
                "can_pay_after_discard": sum(g["retained_named_build"] for g in gs),
                "can_pay_first_window": sum(g["first_window_fundable"] is True for g in gs),
                "scored_named_target": sum(g["completed"] for g in gs),
                "suppressed_offers": sum(g["suppressed_offer"] for g in gs),
                "target_kinds": dict(Counter(g["kind"] for g in gs)),
                "stops": dict(Counter(g["stop"] or "no_own_window" for g in gs)),
            }
        comparisons = {}
        for a, b in (("hand", "stock"), ("follow", "hand"), ("follow", "stock")):
            delta = np.array(
                [
                    int(r["arms"][a]["winner"] == r["seat"])
                    - int(r["arms"][b]["winner"] == r["seat"])
                    for r in group
                ]
            )
            bootstrap = (
                np.random.default_rng(811230).choice(delta, (10000, len(group))).mean(axis=1)
            )
            comparisons[a + "_vs_" + b] = {
                "gains": int(sum(delta == 1)),
                "losses": int(sum(delta == -1)),
                "difference_pp": 100 * delta.mean(),
                "board_bootstrap_95_pp": (100 * np.quantile(bootstrap, [0.025, 0.975])).tolist(),
                "newly_preserved": sum(
                    bool(r["arms"][a]["goal"])
                    and r["arms"][a]["goal"]["retained_named_build"]
                    and not r["arms"][b]["goal"]["retained_named_build"]
                    for r in group
                ),
                "additional_exact_builds": sum(
                    bool(r["arms"][a]["goal"])
                    and r["arms"][a]["goal"]["completed"]
                    and not r["arms"][b]["goal"]["completed"]
                    for r in group
                ),
            }
        output[field] = {"boards": len(group), "arms": entries, "comparisons": comparisons}
    return output


def advance(summary):
    out = []
    for arm in ("hand", "follow"):
        cs = [summary[g]["comparisons"][arm + "_vs_stock"] for g in ("all", "peers", "mixed")]
        net = [c["gains"] - c["losses"] for c in cs]
        condition = (
            arm == "hand"
            or summary["all"]["arms"]["follow"]["scored_named_target"]
            > summary["all"]["arms"]["hand"]["scored_named_target"]
        )
        if (
            net[0] >= 2
            and min(net[1:]) >= -1
            and cs[0]["gains"] + cs[0]["losses"] >= 4
            and condition
        ):
            out.append(arm)
    return out


def write_journal(path, rows):
    raw = b"".join(encode(r) + b"\n" for r in rows)
    path.write_bytes(gzip.compress(raw, mtime=0))
    return sha(raw)


def read_journal(path):
    raw = gzip.decompress(path.read_bytes())
    return list(map(json.loads, raw.splitlines())), sha(raw)


def root_state(slot, version):
    board, seat, chance = (slot[k] for k in ("board", "seat", "chance"))
    driver = ARENA["new_match"](board, seat, "heuristics")
    assert ARENA["layout"](driver.view.board) == slot["layout"]
    focal = DiscardPolicy("stock")
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = (
            PlannerPolicy() if role == "v8" else ARENA["Specialist"](role, chance)
        )
    tape = ChanceTape(chance, driver, reuse_observations=True)
    for _ in range(5000):
        view = FORK["offer"](driver, focal)
        if view.context.version == version:
            assert view.player_id == seat and view.context.kind == "DISCARD"
            return driver, focal
        move = focal.act(view) if view.player_id == seat else driver.opponent_action()
        step = tape.step(driver, view, move)
        assert not step.terminated and not step.truncated
    raise AssertionError("Archived root missing")


def future(snapshot, arm, seed):
    driver, focal = deepcopy(snapshot)
    focal.arm = arm
    tape = ChanceTape(seed, driver, reuse_observations=True)
    deck = sha(encode(driver.env.game.state.development_listdeck))
    for i in range(5000):
        view = FORK["offer"](driver, focal) if i else driver.view
        move = focal.act(view) if view.player_id == driver.learner else driver.opponent_action()
        assert any(move is a for a in view.legal_actions)
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            return {
                **FORK["terminal"](driver, result),
                "goal": focal.goal,
                "deck": deck,
                "rolls": tape.rolls,
            }
    raise AssertionError("Matched future did not terminate")


def natural(row):
    goal = row["arms"]["stock"]["goal"]
    snapshot = root_state(row, goal["version"])
    assert list(snapshot[0].view.hand) == goal["before"]
    futures = []
    for i in range(2):
        seed = ARENA["_key"](811230, row["board"], row["seat"], i, 403)
        arms = {arm: future(snapshot, arm, seed) for arm in ARMS}
        for arm in ARMS:
            assert arms["stock"]["deck"] == arms[arm]["deck"]
            assert all(a == b for a, b in zip(arms["stock"]["rolls"], arms[arm]["rolls"]))
            assert arms[arm]["goal"]["retained_goal"] == goal["retained_goal"]
        futures.append({"seed": seed, "arms": arms})
    return {"board": row["board"], "seat": row["seat"], "field": row["field"], "futures": futures}


def mapped(fn, rows, workers):
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(workers, initializer=_configure_worker) as pool,
    ):
        return list(pool.map(fn, rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "task", choices=["freeze", "screen", "holdout", "natural", "archive", "check"]
    )
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    if args.task == "freeze":
        freeze()
        return
    locked = json.loads((HERE / "freeze.json").read_text())
    assert locked["files"] == identity()
    if args.task == "archive":
        _configure_worker()
        row = archive_case()
        ARENA["dump"](HERE / "archive.json", row)
        print([(a, row["arms"][a]["winner"], row["arms"][a]["goal"]["completed"]) for a in ARMS])
        return
    if args.task == "natural":
        rows, _ = read_journal(HERE / "screen-games.jsonl.gz")
        cases = mapped(natural, [r for r in rows if r["arms"]["stock"]["goal"]][:8], args.workers)
        digest = write_journal(HERE / "natural-games.jsonl.gz", cases)
        wins = {
            a: sum(f["arms"][a]["winner"] == r["seat"] for r in cases for f in r["futures"])
            for a in ARMS
        }
        builds_taken = {
            a: sum(f["arms"][a]["goal"]["completed"] for r in cases for f in r["futures"])
            for a in ARMS
        }
        ARENA["dump"](
            HERE / "natural-summary.json",
            {
                "roots": len(cases),
                "paired_futures": 2 * len(cases),
                "wins": wins,
                "scored_named_target": builds_taken,
                "sha256": digest,
            },
        )
        print(wins)
        return
    if args.task == "check":
        for stage in STAGES:
            if not (HERE / (stage + "-summary.json")).exists():
                continue
            rows, digest = read_journal(HERE / (stage + "-games.jsonl.gz"))
            saved = json.loads((HERE / (stage + "-summary.json")).read_text())
            assert saved["sha256"] == digest and saved["groups"] == summarize(rows)
            assert all(
                all(row[k] == s[k] for k in s)
                for row, s in zip(rows, locked["schedules"][stage], strict=True)
            )
        return
    if args.task == "holdout":
        screen = json.loads((HERE / "screen-summary.json").read_text())
        assert screen["advance"], "No arm reached the independent confirmation gate"
    rows = mapped(game_row, locked["schedules"][args.task], args.workers)
    digest = write_journal(HERE / (args.task + "-games.jsonl.gz"), rows)
    result = summarize(rows)
    ARENA["dump"](
        HERE / (args.task + "-summary.json"),
        {"sha256": digest, "groups": result, "advance": advance(result)},
    )
    print(json.dumps(result["all"]))


if __name__ == "__main__":
    main()
