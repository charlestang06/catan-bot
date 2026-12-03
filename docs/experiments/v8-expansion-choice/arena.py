"""Matched full-game evaluation of competing expansion purchases."""
import argparse
import gzip
import hashlib
import json
import platform
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from colonist_rl.simulator import corrected_game
from colonist_rl.trades import validate_trade_offer
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
PANEL = STUDIES / "v7-improvements/pricing/panel.py"
Specialist = runpy.run_path(str(PANEL))["Specialist"]
STAGES = {"screen": (996821, 128), "confirmation": (996822, 256)}
FIELDS = ("peers", "mixed")
ARMS = ("stock", "challenger")
PURCHASES = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def layout(board):
    tiles = sorted((t.q, t.r, t.resource, t.number) for t in board.tiles)
    ports = sorted(
        (sorted(board.vertices[v] for v in p.vertices), p.resource or "ANY", p.ratio)
        for p in board.ports
    )
    return sha(encode([tiles, ports]))


def previous_layouts():
    prior = set()
    for subdir in ("games", "adoption", "partner-evaluation"):
        book = json.loads((STUDIES / "v7-trade-promotion" / subdir / "boards.json").read_bytes())
        rows = book["boards"]
        prior.update(row["layout"] for row in (rows.values() if isinstance(rows, dict) else rows))
    prior.update(
        row["layout"]
        for row in json.loads((STUDIES / "v8-pricing-at-scale/freeze.json").read_bytes())["schedule"]
    )
    env = corrected_game()
    prior.update(layout(env.reset(982617000 + i).board) for i in range(32))
    return prior


def schedule(stage):
    domain, count = STAGES[stage]
    env = corrected_game()
    rows = []
    for i in range(count):
        board = domain * 1000 + i
        seat = i // 2 % 4
        rows.append({
            "board": board, "seat": seat, "field": FIELDS[i % 2],
            "chance": _key(board, domain, seat), "layout": layout(env.reset(board).board),
        })
    return rows


def source_identity():
    return {
        "engine": verify_engine_installation(), "python": platform.python_version(),
        "numpy": np.__version__, "game_sources_and_lock": _source_digest(),
        "specialists": sha(PANEL.read_bytes()),
        "arena": sha(Path(__file__).read_bytes()),
        "candidate": sha((HERE / "candidate.py").read_bytes()),
        "protocol": sha((HERE / "PROTOCOL.md").read_bytes()),
    }


def lock_sources():
    path = HERE / "freeze.json"
    if path.exists():
        raise ValueError("The experiment is already locked")
    prior = previous_layouts()
    schedules = {name: schedule(name) for name in STAGES}
    layouts = [s["layout"] for rows in schedules.values() for s in rows]
    assert len(set(layouts)) == len(layouts) and not set(layouts) & prior
    dump(path, {"sources": source_identity(), "prior_layouts": len(prior), "stages": schedules})
    print("Frozen", sha(path.read_bytes()), flush=True)


def run_game(slot, arm):
    from candidate import ExpansionChoicePlanner

    board, seat, chance = (slot[k] for k in ("board", "seat", "chance"))
    driver = new_match(board, seat, "heuristics")
    assert layout(driver.view.board) == slot["layout"] and driver.planner_trade_timing == "single"
    focal = PlannerPolicy() if arm == "stock" else ExpansionChoicePlanner()
    assert focal.trade_identity == "protected-pricing+conditional-logit-road-dev-v1"
    roles = ["v8"] * 3 if slot["field"] == "peers" else ["v8", "ore_wheat_sheep", "port"]
    shift = (board + seat) % 3
    for offset, role in enumerate(roles[shift:] + roles[:shift], 1):
        driver.policies[(seat + offset) % 4] = PlannerPolicy() if role == "v8" else Specialist(role, chance)
    tape = ChanceTape(chance, driver, reuse_observations=True)
    deck = sha(encode(driver.env.game.state.development_listdeck))
    purchases = []
    events = []
    for _ in range(5000):
        before = driver.view
        driver.maybe_offer(focal_policy=focal)
        view = driver.view
        if before.context.version != view.context.version:
            offer = view.context.offer
            assert validate_trade_offer(offer, before, before.context) and view.player_id == offer.recipient
            events.append([before.context.version, before.context.turn_number, offer.proposer, "offer", asdict(offer)])
        move = focal.act(view) if view.player_id == seat else driver.opponent_action()
        assert any(legal is move for legal in view.legal_actions)
        if view.context.offer is not None:
            assert move.offer_id == view.context.offer.offer_id
        events.append([view.context.version, view.context.turn_number, view.player_id, "act", asdict(move)])
        if view.player_id == seat and view.context.kind == "PLAY_TURN" and not view.context.free_roads and move.kind in PURCHASES:
            purchases.append([view.context.turn_number, move.kind, move.target])
        result = tape.step(driver, view, move)
        if result.terminated or result.truncated:
            points = [driver.env.observe(p).own_victory_points for p in range(4)]
            assert result.terminated and not result.truncated and result.winner in range(4)
            assert points == list(driver.env._actual_vp()) and points[result.winner] >= 10
            row = {
                "winner": result.winner, "points": points, "turn": view.context.turn_number,
                "deck": deck, "rolls": tape.rolls, "trace": sha(encode(events)),
                "offers": driver.focal_offers, "accepted": driver.focal_offers_accepted,
                "purchases": purchases,
            }
            if arm == "challenger":
                row.update(stats=dict(focal.stats), decisions=focal.decisions)
                assert row["stats"].get("fired", 0) == len(focal.decisions)
            return row, events
    raise ValueError("Game did not resolve")


def paired(slot):
    stock, a = run_game(slot, "stock")
    challenger, b = run_game(slot, "challenger")
    assert stock["deck"] == challenger["deck"]
    assert all(x == y for x, y in zip(stock["rolls"], challenger["rolls"]))
    divergence = next(([first, second] for first, second in zip(a, b) if first != second), None)
    assert bool(divergence) == bool(challenger["decisions"]) == (stock["trace"] != challenger["trace"])
    if divergence:
        first, second = divergence
        decision = challenger["decisions"][0]
        assert first[:4] == second[:4] == [decision["version"], decision["turn"], slot["seat"], "act"]
        for action, key in ((first[4], "stock"), (second[4], "selected")):
            assert all(action[k] == decision[key][k] for k in ("kind", "target"))
    else:
        assert all(stock[key] == challenger[key] for key in stock)
    return {**slot, "stock": stock, "challenger": challenger, "first_divergence": divergence}


def summary(rows, stage):
    report = {}
    domain = STAGES[stage][0]
    for field in ("all", *FIELDS):
        cases = [r for r in rows if field in ("all", r["field"])]
        groups = {}
        wins = Counter()
        capped = Counter()
        stats = Counter()
        for row in cases:
            seat = row["seat"]
            outcome = {}
            for arm in ARMS:
                outcome[arm] = int(row[arm]["winner"] == seat)
                wins[arm] += outcome[arm]
                capped[arm] += min(10, row[arm]["points"][seat])
            groups.setdefault((row["field"], seat), []).append(outcome["challenger"] - outcome["stock"])
            stats.update(row["challenger"]["stats"])
        rng = np.random.default_rng(domain * 1000 + 903)
        estimates = np.zeros(20000, dtype=int)
        for group in sorted(groups):
            values = groups[group]
            estimates += rng.choice(values, (len(estimates), len(values))).sum(axis=1)
        differences = np.concatenate(list(groups.values()))
        n = len(cases)
        change = int(np.count_nonzero(differences))
        report[field] = {
            "boards": n, "wins": dict(wins), "delta_pp": 100 * float(differences.mean()),
            "paired_ci95_pp": (100 * np.quantile(estimates / n, [.025, .975])).tolist(),
            "gained": int(sum(differences == 1)), "lost": int(sum(differences == -1)),
            "changed_focal_outcome_upper95_pp": 100 * (1 - .05 ** (1 / n)) if not change else None,
            "changed_traces": sum(bool(r["first_divergence"]) for r in cases),
            "capped_focal_vp_mean": {arm: capped[arm] / n for arm in ARMS}, "decisions": dict(stats),
        }
    combined = report["all"]
    field_ok = all(report[f]["delta_pp"] >= 0 for f in FIELDS)
    if stage == "screen":
        passed = field_ok and combined["delta_pp"] >= 3 and combined["changed_traces"] >= 8
    else:
        passed = field_ok and combined["delta_pp"] >= 2 and combined["paired_ci95_pp"][0] > 0
    return {"stage": stage, "pass": passed, "fields": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "play", "score", "replay"))
    parser.add_argument("--stage", choices=STAGES, default="screen")
    parser.add_argument("--workers", default=5, choices=range(1, 9), type=int)
    args = parser.parse_args()
    if args.phase == "freeze":
        lock_sources()
        return
    lock_path = HERE / "freeze.json"
    lock = json.loads(lock_path.read_bytes())
    stage = args.stage
    schedule_rows = lock["stages"][stage]
    journal = HERE / f"{stage}-games.jsonl.gz"
    scored = HERE / f"{stage}-summary.json"
    if args.phase != "score":
        assert source_identity() == lock["sources"], "The source differs from the frozen study"
    if args.phase == "play":
        if stage == "confirmation":
            assert json.loads((HERE / "screen-summary.json").read_bytes())["pass"]
        with _single_thread_environment(), ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool:
            rows = list(pool.map(paired, schedule_rows))
        raw = b"".join(encode(row) + b"\n" for row in rows)
        journal.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(journal.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
    assert len(rows) == len(schedule_rows)
    for row, assigned in zip(rows, schedule_rows, strict=True):
        assert all(row[k] == v for k, v in assigned.items())
        assert row["stock"]["deck"] == row["challenger"]["deck"]
        assert all(x == y for x, y in zip(row["stock"]["rolls"], row["challenger"]["rolls"]))
        for arm in ARMS:
            winner = row[arm]["winner"]
            assert winner in range(4) and row[arm]["points"][winner] >= 10
    result = {"freeze_sha256": sha(lock_path.read_bytes()), "journal_sha256": sha(raw), **summary(rows, stage)}
    if args.phase == "play":
        dump(scored, result)
    else:
        assert json.loads(scored.read_bytes()) == result
    if args.phase == "replay":
        _configure_worker()
        for slot, recorded in zip(schedule_rows[:2], rows[:2], strict=True):
            assert encode(paired(slot)) == encode(recorded)
        print("Reproduced first two complete records", sha(raw))
    else:
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
