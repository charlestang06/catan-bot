"""Factorial public-world replay of the archived, closed settlement 31."""

import argparse
import gzip
import json
import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1] / "v8-road-continuations"
sys.path.insert(0, str(PRIOR / "search"))
import rollout

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment

H = runpy.run_path(str(PRIOR / "horizon/study.py"))
ARENA = H["ARENA"]
SOURCE = PRIOR / "search/screen-games.jsonl.gz"
EDGES = (7, 39)
FACTORS = [(m, p) for m in ("fresh", "live") for p in ("peers", "table")]


def load_case():
    rows = [json.loads(line) for line in gzip.decompress(SOURCE.read_bytes()).splitlines()]
    return next(r for r in rows if r["board"] == 811361011)


def branch(world, live, row, edge, memory, lineup):
    driver, focal, tape = deepcopy(world)
    root = driver.view
    seat, site, start = root.player_id, row["target"], root.context.turn_number
    neighborhood = {site, *(v for pair in root.board.edges if site in pair for v in pair)}
    if lineup == "table":
        roles = ["v8", "ore_wheat_sheep", "port"]
        shift = (row["board"] + seat) % 3
        for i, role in enumerate(roles[shift:] + roles[:shift], 1):
            if role != "v8":
                driver.policies[(seat + i) % 4] = ARENA["Specialist"](role, tape.seed)
    if memory == "live":
        focal = deepcopy(live)
        ordinary = row["root"]["stock"]
    else:
        ordinary = focal.act(root).target
    first = None
    blocker_options = []
    checkpoints = {}
    for i in range(3000):
        if i:
            driver.maybe_offer(focal_policy=focal)
        v = driver.view
        t, actor = v.context.turn_number, v.player_id
        if i == 0:
            a = next(a for a in v.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
        else:
            a = focal.act(v) if actor == seat else driver.opponent_action()
        if (
            not first
            and actor != seat
            and any(b.kind == "BUILD_SETTLEMENT" and b.target == 32 for b in v.legal_actions)
        ):
            blocker_options.append([t, actor, a.kind, a.target])
        if a.kind == "BUILD_SETTLEMENT" and a.target in neighborhood and first is None:
            first = {"turn": t, "offset": t - start, "seat": actor, "vertex": a.target}
        native = tape.step(driver, v, a)
        after = native.observation
        assert not native.truncated
        for boundary in (8, 20):
            if str(boundary) in checkpoints or not (
                native.terminated or after.context.turn_number >= start + boundary
            ):
                continue
            points = [p.victory_points for p in after.players]
            lead = points[seat] - max(n for q, n in enumerate(points) if q != seat)
            checkpoints[str(boundary)] = {
                "first": first,
                "terminal": native.winner if native.terminated else None,
                "value": (10 if native.winner == seat else -10) if native.terminated else lead,
                "held": after.players[seat].has_longest_road,
                "turn": after.context.turn_number,
                "visible": points,
            }
        if "20" in checkpoints:
            return {
                "ordinary": ordinary,
                "checkpoints": checkpoints,
                "blocker_options": blocker_options,
            }
    raise RuntimeError("Continuation bound exceeded")


def sample(index):
    row = load_case()
    (actual, live, _), _ = H["capture"](row)
    observed = actual.view
    obs_hash = rollout.digest(asdict(observed))
    assert obs_hash == row["root"]["search"]["observation"]
    seed = (
        row["root"]["search"]["worlds"][index]["seed"]
        if index < 4
        else rollout.worlds._seed("destination-race-factorial-v1", obs_hash, index)
    )
    try:
        world = rollout.worlds.public_world(observed, seed)
    except ValueError as exc:
        return {"index": index, "seed": seed, "unavailable": str(exc)}
    driver, _, tape = world
    hand_hash = rollout.digest(
        {
            "hands": [driver.env._hand(q) for q in range(4)],
            "deck": driver.env.game.state.development_listdeck,
        }
    )
    group = {}
    for memory, lineup in FACTORS:
        outcomes = {str(edge): branch(world, live, row, edge, memory, lineup) for edge in EDGES}
        group[memory + "/" + lineup] = outcomes
        if index < 4 and (memory, lineup) == ("fresh", "peers"):
            expected = row["root"]["search"]["worlds"][index]
            assert (
                hand_hash == expected["sampled_holdings_deck_hash"]
                and tape.seed == expected["future_seed"]
            )
            for edge, key in [(7, "stock"), (39, "site_edge")]:
                after = outcomes[str(edge)]["checkpoints"]["20"]
                old = expected[key]
                assert all(
                    after[k] == old[k2]
                    for k, k2 in [
                        ("turn", "turn"),
                        ("value", "value"),
                        ("held", "holds"),
                        ("visible", "visible_points"),
                        ("terminal", "terminal_winner"),
                    ]
                )
                first = after["first"]
                assert (
                    bool(
                        first
                        and first["seat"] == observed.player_id
                        and first["vertex"] == row["target"]
                    )
                    == old["site"]
                )
    return {"index": index, "seed": seed, "world": hand_hash, "future": tape.seed, "results": group}


def summarize(rows, seat):
    groups = {}
    for group_name, selected in [("original", rows[:4]), ("additional", rows[4:])]:
        group = {}
        for memory, lineup in FACTORS:
            for edge in EDGES:
                records = [
                    r["results"][memory + "/" + lineup][str(edge)]
                    for r in selected
                    if "results" in r
                ]
                for width in ("8", "20"):
                    checks = [r["checkpoints"][width] for r in records]
                    by = [c["first"] for c in checks]
                    group["/".join([memory, lineup, str(edge), width])] = {
                        "worlds": len(checks),
                        "own_exact": sum(
                            bool(e and e["seat"] == seat and e["vertex"] == 31) for e in by
                        ),
                        "own_adjacent": sum(
                            bool(e and e["seat"] == seat and e["vertex"] != 31) for e in by
                        ),
                        "rival_exact": sum(
                            bool(e and e["seat"] != seat and e["vertex"] == 31) for e in by
                        ),
                        "rival_adjacent": sum(
                            bool(e and e["seat"] != seat and e["vertex"] != 31) for e in by
                        ),
                        "rival_32": sum(
                            bool(e and e["seat"] != seat and e["vertex"] == 32) for e in by
                        ),
                        "rival_32_by_45": sum(
                            bool(e and e["seat"] != seat and e["vertex"] == 32 and e["turn"] <= 45)
                            for e in by
                        ),
                        "open": sum(e is None for e in by),
                        "held": sum(c["held"] for c in checks),
                        "rival_32_legal": sum(
                            any(v[0] < 43 + int(width) for v in rec["blocker_options"])
                            for rec in records
                        ),
                    }
        groups[group_name] = group
    return groups


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check", "replay"))
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    path = HERE / "worlds.jsonl.gz"
    row = load_case()
    original, prefix = H["capture"](row)
    for key, edge in zip(("stock", "roads"), EDGES, strict=True):
        replay, _, _ = H["branch"](original, prefix, row, edge, None)
        assert all(replay[k] == v for k, v in row[key].items())
    if a.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(a.workers, initializer=_configure_worker) as ex,
        ):
            rows = list(ex.map(sample, range(12)))
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))
    rows = list(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
    assert [r["index"] for r in rows] == list(range(12))
    assert all("results" in r for r in rows[:4])
    if a.mode == "replay":
        assert sample(0) == rows[0] and sample(4) == rows[4]
    summary = {
        "game": row["board"],
        "seat": row["seat"],
        "turn": row["root"]["turn"],
        "archived_results": {
            k: row[k] for k in ("stock", "roads", "stock_outcome", "roads_outcome")
        },
        "sources": {
            p.name: ARENA["sha"](p.read_bytes())
            for p in (SOURCE, HERE / "PROTOCOL.md", Path(__file__), path)
        },
        "coverage": sum("results" in r for r in rows),
        "groups": summarize(rows, row["seat"]),
    }
    dest = HERE / "summary.json"
    if a.mode == "run":
        ARENA["dump"](dest, summary)
    else:
        assert json.loads(dest.read_bytes()) == summary
    print("Published public worlds", summary["coverage"], "of", len(rows), flush=True)


if __name__ == "__main__":
    main()
