"""Registered complete-game waiting-cost comparison and independent journal scorer."""

import argparse
import ast
import gzip
import importlib.util
import json
import platform
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.planner import PlannerPolicy
from colonist_rl.simulator import corrected_game
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
ROOT = STUDIES.parents[1]
PREVIOUS = STUDIES / "v8-conditional-settlement"
OLD_RUNNER = PREVIOUS / "arena/run.py"
spec = importlib.util.spec_from_file_location("conditional_arena", OLD_RUNNER)
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
arena = previous.arena
ARMS = ("stock", "safety", "priced")
COMPARISONS = (("priced", "stock"), ("priced", "safety"), ("safety", "stock"))
STAGES = {"screen": (997783, 128), "confirmation": (997784, 384)}


def runtime_files(entrypoints):
    """Follow local Python imports, including imports nested inside policy methods."""
    queue = []
    for path in entrypoints:
        if path.suffix != ".py":
            continue
        package = None
        for base in (ROOT / "src", ROOT):
            if path.is_relative_to(base):
                parts = path.relative_to(base).parent.parts
                if parts[0] in ("colonist_rl", "tools"):
                    package = ".".join(parts)
                    break
        queue.append((path, package))
    seen = {}

    def enqueue(module):
        top = module.split(".", 1)[0]
        if top not in ("colonist_rl", "tools"):
            return
        base = ROOT / "src" if top == "colonist_rl" else ROOT
        parts = module.split(".")
        for length in range(1, len(parts) + 1):
            package = base.joinpath(*parts[:length], "__init__.py")
            if package.is_file() and package not in seen:
                queue.append((package, ".".join(parts[:length])))
        source = base.joinpath(*parts).with_suffix(".py")
        if source.is_file() and source not in seen:
            queue.append((source, module.rpartition(".")[0]))

    while queue:
        path, package = queue.pop()
        if path in seen:
            continue
        raw = path.read_bytes()
        seen[path] = arena.sha(raw)
        for node in ast.walk(ast.parse(raw, filename=str(path))):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    enqueue(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level and not package:
                    continue
                module = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                enqueue(module)
                for alias in node.names:
                    enqueue(module + "." + alias.name)
    return {str(path.relative_to(ROOT)): digest for path, digest in sorted(seen.items())}


def sources():
    files = [
        Path(__file__).resolve(), HERE / "PROTOCOL.md", OLD_RUNNER, PREVIOUS / "policy/candidate.py",
        previous.OLD / "arena.py", arena.PANEL, previous.OLD / "card-forks/full-games/candidate.py",
        previous.OLD / "card-forks/study.py", ROOT / "src/colonist_rl/planner/policy.py",
        ROOT / "src/colonist_rl/planner/waiting_cost.py",
    ]
    return {
        "files": {str(path.relative_to(ROOT)): arena.sha(path.read_bytes()) for path in files},
        "runtime_imports": runtime_files(files),
        "environment_lock": arena.sha((ROOT / "uv.lock").read_bytes()),
        "engine": verify_engine_installation(),
        "python": platform.python_version(),
        "numpy": np.__version__,
    }


def freeze():
    path = HERE / "freeze.json"
    if path.exists():
        raise RuntimeError("Both schedules already have a source lock")
    # Require the opt-in constructor as well as its implementation on disk before freezing.
    assert PlannerPolicy(waiting_cost=True).waiting_cost_decision is None
    seen = arena.previous_layouts()
    historical = [*json.loads((previous.OLD / "freeze.json").read_bytes())["stages"].values(),
                  *json.loads((PREVIOUS / "arena/freeze.json").read_bytes())["stages"].values()]
    for name in ("card-forks/full-games", "road-opportunities"):
        historical.append(json.loads((previous.OLD / name / "freeze.json").read_bytes())["schedule"])
    historical.append(json.loads((PREVIOUS / "forks/freeze.json").read_bytes())["schedule"])
    for slots in historical:
        seen.update(s["layout"] for s in slots)
    env = corrected_game()
    for domain, n in ((997431, 48), (997781, 96)):
        seen.update(arena.layout(env.reset(domain * 1000 + i).board) for i in range(n))
    prior = len(seen)
    stages = {}
    for stage, (domain, n) in STAGES.items():
        rows = []
        for i in range(n):
            board, seat = domain * 1000 + i, i // 2 % 4
            layout = arena.layout(env.reset(board).board)
            assert layout not in seen
            seen.add(layout)
            rows.append({"board": board, "seat": seat, "field": arena.FIELDS[i % 2],
                         "chance": arena._key(board, domain, seat), "layout": layout})
        stages[stage] = rows
    arena.dump(path, {"sources": sources(), "earlier_layouts": prior, "stages": stages})
    print("Frozen", arena.sha(path.read_bytes()), flush=True)


class PricedRecorder:
    """Adapt the production diagnostic to the existing full-game journal interface."""

    def __init__(self):
        self.policy = PlannerPolicy(waiting_cost=True)

    def __getattr__(self, name):
        return getattr(self.policy, name)

    @property
    def decisions(self):
        opportunity = self.policy.waiting_cost_decision
        return [opportunity] if buys_card(opportunity) else []

    @property
    def stats(self):
        return {"fired": len(self.decisions)}


def buys_card(record):
    return record is not None and record["selected"]["kind"] == "BUY_DEVELOPMENT_CARD"


def first_difference(original, other):
    return next(((a, b) for a, b in zip(original, other) if a != b), None)


def validate_intervention(original, other, record):
    if not buys_card(record):
        assert original == other
        return
    a, b = first_difference(original, other)
    assert a[:4] == b[:4] and a[0] == record["version"] and a[1] == record["turn"]
    assert a[3] == "act"
    for event, name in ((a, "stock"), (b, "selected")):
        assert all(event[4][k] == record[name][k] for k in ("kind", "target"))


def collect(slot):
    stock, original, _ = previous.play_arm(slot, "stock")
    safety, previous_events, safety_decision = previous.play_arm(slot, "selective")
    recorder = PricedRecorder()
    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = lambda: recorder
    with patch.dict(sys.modules, {"candidate": shim}):
        priced, priced_events = arena.run_game(slot, "challenger")
    priced_decision = recorder.policy.waiting_cost_decision
    assert bool(safety_decision) == bool(priced_decision)
    if priced_decision:
        for key in ("version", "turn", "stock", "hand"):
            assert safety_decision[key] == priced_decision[key]
        assert priced_decision["stock"]["kind"] == "BUILD_SETTLEMENT"
    row = {**slot, "stock": stock, "decisions": {"safety": safety_decision, "priced": priced_decision},
           "deferred_sites": {}}
    for arm, outcome, events, record in (
        ("safety", safety, previous_events, safety_decision),
        ("priced", priced, priced_events, priced_decision),
    ):
        validate_intervention(original, events, record)
        row[arm] = {k: outcome[k] for k in stock}
        row["deferred_sites"][arm] = previous.site_fate(events, slot, record) if buys_card(record) else None
    return row


def verify(rows, slots):
    assert len(rows) == len(slots)
    assert Counter((r["field"], r["seat"]) for r in rows) == {
        (f, s): len(rows) // 8 for f in arena.FIELDS for s in range(4)}
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        original = row["stock"]
        assert bool(row["decisions"]["safety"]) == bool(row["decisions"]["priced"])
        for arm in ARMS:
            game = row[arm]
            assert game["winner"] in range(4) and game["points"][game["winner"]] >= 10
            assert game["deck"] == original["deck"]
            assert all(a == b for a, b in zip(original["rolls"], game["rolls"]))
            if arm == "stock":
                continue
            record = row["decisions"][arm]
            fate = row["deferred_sites"][arm]
            if buys_card(record):
                assert game["trace"] != original["trace"] and fate
                target = record["stock"]["target"]
                hits = [turn for turn, kind, v in game["purchases"] if kind == "BUILD_SETTLEMENT" and v == target]
                assert hits == ([fate["turn"]] if fate["status"] == "exact_focal" else [])
            else:
                assert game == original and fate is None


def outcomes(rows):
    wins = {arm: sum(r[arm]["winner"] == r["seat"] for r in rows) for arm in ARMS}
    cases = [r for r in rows if r["decisions"]["priced"]]
    patterns, fates, early = Counter(), {arm: Counter() for arm in ARMS[1:]}, Counter()
    for row in cases:
        label = "/".join("card" if buys_card(row["decisions"][arm]) else "settle" for arm in ARMS[1:])
        patterns[label] += 1
        for arm in ARMS[1:]:
            fate = row["deferred_sites"][arm]
            if fate is not None:
                fates[arm][fate["status"]] += 1
                early[arm] += fate["status"] == "exact_focal" and fate["elapsed_table_turns"] <= 8
    return {"boards": len(rows), "wins": wins, "eligible": len(cases), "patterns_safety_priced": patterns,
            "fates": fates, "exact_within_two_own_turns": early}


def summarize(rows, stage):
    panels = {}
    for field in ("all", *arena.FIELDS):
        cases = [r for r in rows if field in ("all", r["field"])]
        panels[field] = {**outcomes(cases),
                         "paired": {f"{a}_minus_{b}": previous.paired_delta(cases, a, b, STAGES[stage][0])
                                    for a, b in COMPARISONS}}
    all_cases = panels["all"]
    primary = all_cases["paired"]["priced_minus_stock"]
    gates = {
        "gain_at_least_two_points": primary["delta_pp"] >= 2,
        "nonnegative_in_each_field": all(panels[f]["paired"]["priced_minus_stock"]["delta_pp"] >= 0
                                         for f in arena.FIELDS),
        "at_least_safety": all_cases["paired"]["priced_minus_safety"]["delta_pp"] >= 0,
    }
    if stage == "screen":
        gates["six_card_overrides"] = sum(buys_card(r["decisions"]["priced"]) for r in rows) >= 6
    else:
        gates["positive_lower_95"] = primary["ci95_pp"][0] > 0
    examples = {}
    for label, assigned in (("gain", primary["gained"]), ("loss", primary["lost"]),
                            ("card", [r["board"] for r in rows if buys_card(r["decisions"]["priced"])]),
                            ("settle", [r["board"] for r in rows if r["decisions"]["priced"]
                                        and not buys_card(r["decisions"]["priced"])])):
        if assigned:
            examples[label] = assigned[0]
    return {"stage": stage, "passed": all(gates.values()), "gates": gates, "panels": panels, "examples": examples}


def controls():
    book = gzip.decompress((PREVIOUS / "arena/screen-games.jsonl.gz").read_bytes())
    recorded = [json.loads(line) for line in book.splitlines()]
    choices = [recorded[0], recorded[1]]
    for gate in (True, False):
        choices.append(next(r for r in recorded if r["opportunity"] and r["opportunity"]["forecast"]["accept"] == gate))
    selected = {r["board"]: r for r in choices}
    for row in selected.values():
        slot = {k: row[k] for k in ("board", "seat", "field", "chance", "layout")}
        for arm in ("stock", "selective"):
            game, _, decision = previous.play_arm(slot, arm)
            assert arena.encode(game) == arena.encode(row[arm])
            if arm == "selective":
                assert arena.encode(decision) == arena.encode(row["opportunity"])
    print("Off-panel controls reproduced", sorted(selected), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "controls", "play", "score", "replay"))
    parser.add_argument("--stage", choices=STAGES, default="screen")
    parser.add_argument("--workers", choices=range(1, 7), type=int, default=5)
    args = parser.parse_args()
    if args.phase == "freeze":
        freeze()
        return
    lock_bytes = (HERE / "freeze.json").read_bytes()
    lock = json.loads(lock_bytes)
    if args.phase != "score":
        assert sources() == lock["sources"]
    if args.phase == "controls":
        _configure_worker()
        controls()
        return
    slots = lock["stages"][args.stage]
    archive = HERE / f"{args.stage}-games.jsonl.gz"
    score = HERE / f"{args.stage}-summary.json"
    if args.phase == "play":
        if args.stage == "confirmation":
            assert json.loads((HERE / "screen-summary.json").read_bytes())["passed"]
        rows = []
        with _single_thread_environment(), ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool:
            for row in pool.map(collect, slots):
                rows.append(row)
                if len(rows) % 16 == 0:
                    print("Resolved", len(rows), "of", len(slots), flush=True)
        verify(rows, slots)
        raw = b"".join(arena.encode(r) + b"\n" for r in rows)
        archive.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(archive.read_bytes())
        rows = [json.loads(line) for line in raw.splitlines()]
        verify(rows, slots)
    result = {"freeze_sha256": arena.sha(lock_bytes), "journal_sha256": arena.sha(raw),
              **summarize(rows, args.stage)}
    if args.phase == "play":
        arena.dump(score, result)
    else:
        assert result == json.loads(score.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        boards = {rows[0]["board"], rows[1]["board"]}
        if "card" in result["examples"]:
            boards.add(result["examples"]["card"])
        for slot, recorded in zip(slots, rows, strict=True):
            if slot["board"] in boards:
                assert arena.encode(collect(slot)) == arena.encode(recorded)
        print("All three arms reproduced on", sorted(boards), flush=True)
    print(json.dumps({"wins": result["panels"]["all"]["wins"], "gate": result["gates"],
                      "primary": result["panels"]["all"]["paired"]["priced_minus_stock"]}), flush=True)


if __name__ == "__main__":
    main()
