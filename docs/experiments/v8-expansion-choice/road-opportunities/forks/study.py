"""Branch a frozen stock road and alternative edge from the original planner memory."""

import argparse
import gzip
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import audit

arena = audit.arena
DOMAIN = 999127
ARMS = ("stock", "alternative")


def source():
    raw = gzip.decompress((HERE.parent / "games.jsonl.gz").read_bytes())
    original = json.loads((HERE.parent / "summary.json").read_bytes())
    assert arena.sha(raw) == original["journal_sha256"]
    return [json.loads(line) for line in raw.splitlines()]


def registration():
    roots = []
    for row in source():
        for m in row["roads"]:
            if not m["pairs"] or any(p["edge"] == m["stock_edge"] for p in m["pairs"]):
                continue
            safe = [(p["edge"], p["first"], p["second"]) for p in m["pairs"]
                    if not p["rivals_first"] and not p["rivals_second_after_first"]]
            assert safe and m["funded_after_road"] == 0
            edge, first, second = min(safe)
            roots.append({
                "board": row["board"], "field": row["field"], "seat": row["seat"],
                "turn": m["turn"], "version": m["version"], "stock": m["stock_edge"],
                "alternative": edge, "first": first, "retained": second,
                "seeds": [arena._key(DOMAIN, row["board"], row["seat"], index) for index in range(8)],
            })
            break
    assert len(roots) == 8 and len({s for r in roots for s in r["seeds"]}) == 64
    return {
        "protocol_sha256": arena.sha((HERE / "PROTOCOL.md").read_bytes()),
        "script_sha256": arena.sha(Path(__file__).read_bytes()),
        "parent_journal_sha256": json.loads((HERE.parent / "summary.json").read_bytes())["journal_sha256"],
        "roots": roots,
    }


def restore(root, row):
    snapshots = []
    planners = []
    original_planner = audit.PlannerPolicy

    def planner():
        policy = original_planner()
        planners.append(policy)
        return policy

    class RootTape(audit.ChanceTape):
        def step(self, driver, view, action):
            if view.context.version == root["version"]:
                assert (view.player_id, view.context.turn_number, action.kind, action.target) == (
                    root["seat"], root["turn"], "BUILD_ROAD", root["stock"])
                assert any(a.kind == "BUILD_ROAD" and a.target == root["alternative"]
                           for a in view.legal_actions)
                snapshots.append(deepcopy((driver, planners[0])))
            return super().step(driver, view, action)

    slot = {k: row[k] for k in ("board", "field", "seat", "chance", "layout")}
    with patch.object(audit, "PlannerPolicy", planner), patch.object(audit, "ChanceTape", RootTape):
        replay = audit.play(slot)
    assert arena.encode(replay) == arena.encode(row)
    complete, events = arena.run_game(slot, "stock")
    assert complete["trace"] == row["trace"] and complete["points"] == row["points"]
    cursor, = [i for i, event in enumerate(events)
               if event[:4] == [root["version"], root["turn"], root["seat"], "act"]]
    assert events[cursor][4]["target"] == root["stock"] and len(snapshots) == 1
    return *snapshots[0], arena.sha(arena.encode(events[:cursor]))


def future(snapshot, root, edge, seed):
    driver, focal = deepcopy(snapshot)
    seat = root["seat"]
    tape = arena.ChanceTape(seed, driver, reuse_observations=True)
    deck = arena.sha(arena.encode(driver.env.game.state.development_listdeck))
    acquired = {}
    for step in range(5000):
        if step:
            before = driver.view
            driver.maybe_offer(focal_policy=focal)
            if before.context.version != driver.view.context.version:
                assert arena.validate_trade_offer(driver.view.context.offer, before, before.context)
        v = driver.view
        if not step:
            move = next(a for a in v.legal_actions if a.kind == "BUILD_ROAD" and a.target == edge)
        elif v.player_id == seat:
            move = focal.act(v)
            if move.kind == "BUILD_SETTLEMENT":
                for site in ("first", "retained"):
                    if move.target == root[site]:
                        assert site not in acquired
                        acquired[site] = v.context.turn_number
        else:
            move = driver.opponent_action()
        assert any(a is move for a in v.legal_actions)
        result = tape.step(driver, v, move)
        if result.terminated or result.truncated:
            points = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            return {"winner": result.winner, "points": points, "turn": v.context.turn_number,
                    "acquired": acquired, "rolls": tape.rolls, "deck": deck}
    raise AssertionError("Unresolved continuation")


def collect(root):
    row = next(r for r in source() if r["board"] == root["board"])
    driver, focal, prefix = restore(root, row)
    futures = []
    for seed in root["seeds"]:
        games = {a: future((driver, focal), root, root[a], seed) for a in ARMS}
        a, b = games.values()
        assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
        futures.append({"seed": seed, **games})
    return {**root, "prefix_sha256": prefix, "original_trace": row["trace"], "futures": futures}


def tally(rows):
    result = {arm: Counter() for arm in ARMS}
    gained = lost = 0
    for row in rows:
        assert [f["seed"] for f in row["futures"]] == row["seeds"]
        for future_row in row["futures"]:
            a, b = (future_row[arm] for arm in ARMS)
            assert a["deck"] == b["deck"] and all(x == y for x, y in zip(a["rolls"], b["rolls"]))
            wins = [g["winner"] == row["seat"] for g in (a, b)]
            gained += wins == [False, True]
            lost += wins == [True, False]
            for arm in ARMS:
                game = future_row[arm]
                assert game["points"][game["winner"]] >= 10
                counts = result[arm]
                counts["wins"] += game["winner"] == row["seat"]
                for horizon, limit in (("early", row["turn"] + 8), ("eventual", game["turn"])):
                    sites = {k for k, t in game["acquired"].items() if row["turn"] <= t <= limit}
                    for k in ("first", "retained"):
                        counts[f"{horizon}_{k}"] += k in sites
                    counts[f"{horizon}_both"] += len(sites) == 2
    return {"roots": len(rows), "pairs": sum(len(r["seeds"]) for r in rows),
            **result, "gained": gained, "lost": lost}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("lock", "run", "score"))
    args = p.parse_args()
    locked = HERE / "freeze.json"
    if args.phase == "lock":
        assert not locked.exists()
        arena.dump(locked, registration())
        print(arena.sha(locked.read_bytes()))
        return
    assert json.loads(locked.read_bytes()) == registration()
    inherited = json.loads((HERE.parent / "freeze.json").read_bytes())
    assert inherited["source"] == arena.sha(Path(audit.__file__).read_bytes())
    assert inherited["reused_arena"] == arena.sha(Path(arena.__file__).read_bytes())
    assert inherited["game_source"] == audit._source_digest()
    roots = json.loads(locked.read_bytes())["roots"]
    journal = HERE / "futures.jsonl.gz"
    if args.phase == "run":
        with arena._single_thread_environment(), ProcessPoolExecutor(4, initializer=arena._configure_worker) as pool:
            rows = list(pool.map(collect, roots))
        journal.write_bytes(gzip.compress(b"".join(arena.encode(r) + b"\n" for r in rows), mtime=0))
    raw = gzip.decompress(journal.read_bytes())
    rows = [json.loads(l) for l in raw.splitlines()]
    for row, root in zip(rows, roots, strict=True):
        assert all(row[k] == v for k, v in root.items())
    summary = {"journal_sha256": arena.sha(raw), "freeze_sha256": arena.sha(locked.read_bytes()),
               "all": tally(rows),
               "fields": {f: tally([r for r in rows if r["field"] == f]) for f in audit.FIELD},
               "by_board": {str(r["board"]): tally([r]) for r in rows}}
    if args.phase == "run":
        arena.dump(HERE / "summary.json", summary)
    else:
        assert summary == json.loads((HERE / "summary.json").read_bytes())
    print(json.dumps(summary["all"]))


if __name__ == "__main__":
    main()
