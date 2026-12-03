"""Play and rescore the registered three-way full-game comparison."""

import argparse
import gzip
import importlib.util
import json
import platform
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import numpy as np

from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.simulator import corrected_game
from tools.fast_paired_study import _configure_worker, _single_thread_environment, _source_digest

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
OLD = STUDIES / "v8-expansion-choice"
POLICY = HERE.parent / "policy/candidate.py"
ARMS = ("stock", "unconditional", "selective")
COMPARISONS = (("selective", "stock"), ("selective", "unconditional"), ("unconditional", "stock"))
STAGES = {"screen": (999341, 256), "confirmation": (999342, 512)}


def load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {name: module}):
        spec.loader.exec_module(module)
    return module


arena = load_file("previous_settlement_arena", OLD / "arena.py")


@cache
def policies():
    return load_file("conditional_defer_policy", POLICY)


def identity():
    files = [Path(__file__), HERE / "PROTOCOL.md", POLICY, OLD / "arena.py", arena.PANEL,
             OLD / "card-forks/full-games/candidate.py", OLD / "card-forks/study.py"]
    return {
        "files": {str(p.relative_to(STUDIES)): arena.sha(p.read_bytes()) for p in files},
        "game_sources_and_lock": _source_digest(), "engine": verify_engine_installation(),
        "python": platform.python_version(), "numpy": np.__version__,
    }


def freeze():
    target = HERE / "freeze.json"
    if target.exists():
        raise RuntimeError("Both schedules have already been frozen")
    layouts = arena.previous_layouts()
    source_counts = {"earlier_pricing": len(layouts)}
    first = json.loads((OLD / "freeze.json").read_bytes())["stages"]
    for name, slots in first.items():
        layouts.update(x["layout"] for x in slots)
        source_counts["previous_" + name] = len(slots)
    for directory in ("card-forks/full-games", "road-opportunities"):
        slots = json.loads((OLD / directory / "freeze.json").read_bytes())["schedule"]
        layouts.update(x["layout"] for x in slots)
        source_counts[directory] = len(slots)
    game = corrected_game()
    for domain, n in ((997431, 48), (999243, 128)):
        layouts.update(arena.layout(game.reset(domain * 1000 + i).board) for i in range(n))
        source_counts[str(domain)] = n
    prior = len(layouts)
    stages = {}
    for stage, (domain, count) in STAGES.items():
        slots = []
        for i in range(count):
            seat, board = i // 2 % 4, domain * 1000 + i
            layout = arena.layout(game.reset(board).board)
            assert layout not in layouts
            layouts.add(layout)
            slots.append({"board": board, "seat": seat, "field": arena.FIELDS[i % 2],
                          "chance": arena._key(board, domain, seat), "layout": layout})
        stages[stage] = slots
    arena.dump(target, {"sources": identity(), "previous_layouts": prior,
                        "source_board_counts": source_counts, "stages": stages})
    print("Frozen", arena.sha(target.read_bytes()), flush=True)


def play_arm(slot, arm):
    candidates = policies()
    instances = []

    def make_player():
        actor = candidates.CardFirstPlanner() if arm == "unconditional" else candidates.ConditionalCardPlanner()
        instances.append(actor)
        return actor

    shim = ModuleType("candidate")
    shim.ExpansionChoicePlanner = make_player
    kind = "stock" if arm == "stock" else "challenger"
    with patch.dict(sys.modules, {"candidate": shim}):
        game, events = arena.run_game(slot, kind)
    opportunity = instances[0].opportunities if arm == "selective" else []
    assert len(opportunity) <= 1
    return game, events, opportunity[0] if opportunity else None


def site_fate(events, slot, decision):
    site = decision["stock"]["target"]
    edges = corrected_game().reset(slot["board"]).board.edges
    neighbors = {v for edge in edges if site in edge for v in edge if v != site}
    assert len(neighbors) in (2, 3)
    for version, turn, actor, kind, action in events:
        if version <= decision["version"] or kind != "act" or action["kind"] != "BUILD_SETTLEMENT":
            continue
        vertex = action["target"]
        if vertex != site and vertex not in neighbors:
            continue
        where = "exact" if vertex == site else "blocked_adjacent"
        owner = "focal" if actor == slot["seat"] else "rival"
        elapsed = turn - decision["turn"]
        assert elapsed >= 0 and (owner != "focal" or elapsed % 4 == 0)
        return {"status": where + "_" + owner, "actor": actor, "vertex": vertex,
                "turn": turn, "elapsed_table_turns": elapsed}
    return {"status": "open_at_end"}


def collect(slot):
    stock, original, _ = play_arm(slot, "stock")
    card, changed, _ = play_arm(slot, "unconditional")
    selective, selected, opp = play_arm(slot, "selective")
    switched = card["decisions"]
    assert len(switched) == int(opp is not None)
    accepted = bool(selective["decisions"])
    assert accepted == bool(opp and opp["forecast"]["accept"])
    assert selected == (changed if accepted else original)
    candidate_base = {k: selective[k] for k in stock}
    expected = card if accepted else stock
    assert candidate_base == {k: expected[k] for k in stock}
    first = next(([a, b] for a, b in zip(original, changed) if a != b), None)
    assert bool(first) == bool(switched) == (stock["trace"] != card["trace"])
    fate = None
    if switched:
        d, = switched
        assert all(d[k] == opp[k] for k in ("version", "turn", "stock", "prior_target", "hand"))
        assert first[0][:4] == first[1][:4] == [d["version"], d["turn"], slot["seat"], "act"]
        for ev, name in zip(first, ("stock", "selected"), strict=True):
            assert all(ev[4][k] == d[name][k] for k in ("kind", "target"))
        fate = site_fate(changed, slot, d)
        if accepted:
            assert fate == site_fate(selected, slot, d)
    else:
        assert changed == original
    return {**slot, "stock": stock, "unconditional": card, "selective": selective,
            "opportunity": opp, "first_divergence": first, "if_card_site": fate}


def verify(rows, slots):
    assert len(rows) == len(slots)
    assert Counter((r["field"], r["seat"]) for r in rows) == {
        (f, s): len(rows) // 8 for f in arena.FIELDS for s in range(4)}
    for row, slot in zip(rows, slots, strict=True):
        assert all(row[k] == v for k, v in slot.items())
        stock, card, selective = (row[arm] for arm in ARMS)
        for game in (stock, card, selective):
            assert game["winner"] in range(4) and game["points"][game["winner"]] >= 10
            assert stock["deck"] == game["deck"]
            assert all(x == y for x, y in zip(stock["rolls"], game["rolls"]))
        opp = row["opportunity"]
        assert bool(opp) == bool(card["decisions"]) == bool(row["first_divergence"])
        assert bool(selective["decisions"]) == bool(opp and opp["forecast"]["accept"])
        expected = card if selective["decisions"] else stock
        assert all(selective[k] == expected[k] for k in stock)
        if opp:
            assert opp["forecast"]["target"] == opp["stock"]["target"]
            fate = row["if_card_site"]
            deliveries = [t for t, a, v in card["purchases"]
                          if a == "BUILD_SETTLEMENT" and v == opp["stock"]["target"]]
            assert deliveries == ([fate["turn"]] if fate["status"] == "exact_focal" else [])
        else:
            assert all(stock[k] == card[k] for k in stock) and row["if_card_site"] is None


def paired_delta(rows, new, baseline, domain):
    groups = defaultdict(list)
    gained, lost = [], []
    for r in rows:
        seat = r["seat"]
        delta = int(r[new]["winner"] == seat) - int(r[baseline]["winner"] == seat)
        groups[(r["field"], seat)].append(delta)
        if delta == 1:
            gained.append(r["board"])
        elif delta == -1:
            lost.append(r["board"])
    rng = np.random.default_rng(domain * 1000 + 903)
    samples = np.zeros(20000, dtype=int)
    for stratum in sorted(groups):
        vals = groups[stratum]
        samples += rng.choice(vals, (len(samples), len(vals))).sum(axis=1)
    denominator = len(rows)
    return {"delta_pp": 100 * (len(gained) - len(lost)) / denominator,
            "ci95_pp": np.quantile(100 * samples / denominator, [.025, .975]).tolist(),
            "gained": gained, "lost": lost}


def group(row):
    opp = row["opportunity"]
    if not opp:
        return "ineligible"
    return "accepted" if opp["forecast"]["accept"] else "declined"


def outcomes(rows):
    sites, delays, reasons = Counter(), Counter(), Counter()
    wins = {arm: sum(r[arm]["winner"] == r["seat"] for r in rows) for arm in ARMS}
    for r in rows:
        if r["opportunity"] is None:
            continue
        reasons[r["opportunity"]["forecast"]["reason"]] += 1
        fate = r["if_card_site"]
        sites[fate["status"]] += 1
        if fate["status"] == "exact_focal":
            delays[fate["elapsed_table_turns"] // 4] += 1
    reached = sites["exact_focal"]
    count = sites.total()
    return {
        "boards": len(rows), "focal_wins": wins, "gate_reasons": dict(reasons),
        "site_if_card_first": dict(sites), "own_turns_to_delivery": {str(t): v for t, v in sorted(delays.items())},
        "delivery_fraction": reached / count if count else None,
        "delivery_odds_counts": [reached, count - reached] if count else None,
    }


def summarize(rows, stage):
    panels = {}
    for field in ("all", *arena.FIELDS):
        cases = [r for r in rows if field == "all" or r["field"] == field]
        panels[field] = {
            **outcomes(cases),
            "comparisons": {new + "_vs_" + baseline: paired_delta(cases, new, baseline, STAGES[stage][0])
                            for new, baseline in COMPARISONS},
            "opportunities": {g: outcomes([r for r in cases if group(r) == g])
                              for g in ("accepted", "declined", "ineligible")},
        }
    total = panels["all"]
    primary = "selective_vs_stock"
    gates = {
        "gain_at_least_two_points": total["comparisons"][primary]["delta_pp"] >= 2,
        "nonnegative_each_field": all(panels[f]["comparisons"][primary]["delta_pp"] >= 0 for f in arena.FIELDS),
        "at_least_unconditional": total["comparisons"]["selective_vs_unconditional"]["delta_pp"] >= 0,
    }
    if stage == "screen":
        gates["at_least_12_accepted"] = total["opportunities"]["accepted"]["boards"] >= 12
    else:
        gates["positive_lower_bound"] = total["comparisons"][primary]["ci95_pp"][0] > 0
    return {"stage": stage, "passed": all(gates.values()), "gates": gates, "panels": panels}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "play", "score", "replay"))
    parser.add_argument("--stage", choices=STAGES, default="screen")
    parser.add_argument("--workers", choices=range(1, 9), type=int, default=4)
    args = parser.parse_args()
    if args.phase == "freeze":
        freeze()
        return

    lock_bytes = (HERE / "freeze.json").read_bytes()
    lock = json.loads(lock_bytes)
    assert identity() == lock["sources"]
    stage = args.stage
    slots = lock["stages"][stage]
    archive, score = (HERE / f"{stage}-{suffix}" for suffix in ("games.jsonl.gz", "summary.json"))
    if args.phase == "play":
        if stage == "confirmation":
            assert json.loads((HERE / "screen-summary.json").read_bytes())["passed"]
        with _single_thread_environment(), ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool:
            rows = []
            for r in pool.map(collect, slots):
                rows.append(r)
                if len(rows) % 32 == 0:
                    print(f"Resolved {len(rows)} / {len(slots)} boards", flush=True)
        verify(rows, slots)
        raw = b"".join(arena.encode(r) + b"\n" for r in rows)
        archive.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(archive.read_bytes())
        rows = [json.loads(line) for line in raw.splitlines()]
        verify(rows, slots)

    result = {"freeze_sha256": arena.sha(lock_bytes), "journal_sha256": arena.sha(raw),
              **summarize(rows, stage)}
    if args.phase == "play":
        arena.dump(score, result)
    else:
        assert result == json.loads(score.read_bytes())
    if args.phase == "replay":
        _configure_worker()
        selected = {slots[0]["board"], slots[1]["board"]}
        for g in ("accepted", "declined"):
            sample = next((r for r in rows if group(r) == g), None)
            if sample:
                selected.add(sample["board"])
        for slot, row in zip(slots, rows, strict=True):
            if slot["board"] in selected:
                assert arena.encode(collect(slot)) == arena.encode(row)
        print("Reproduced all three full games on", sorted(selected), flush=True)
    panel = result["panels"]["all"]
    print(json.dumps({"wins": panel["focal_wins"], "gate": result["gates"],
                      "pass": result["passed"], "primary": panel["comparisons"]["selective_vs_stock"]}), flush=True)


if __name__ == "__main__":
    main()
