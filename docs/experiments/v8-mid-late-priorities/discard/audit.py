"""Measure public point-build purchasing power after a forced discard."""

import argparse
import gzip
import json
import runpy
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.contracts import RESOURCES, Road
from colonist_rl.planner.public_turn_planner import _initial_projection
from colonist_rl.planner.road_award_defense import _holder, _lengths
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.settlement_sites import connectable_road_edges, connected_settlement_sites
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
AGENT = runpy.run_path(str(HERE.parent / "agent/audit.py"))


def scoring_builds(view):
    actor = view.player_id
    own = next(p for p in view.players if p.player_id == actor)
    options = {}
    if own.cities_left:
        options["BUILD_CITY"] = [
            b.vertex for b in view.buildings if b.owner == actor and b.level == 1
        ]
    if own.settlements_left:
        options["BUILD_SETTLEMENT"] = list(
            connected_settlement_sites(view.board, view.buildings, view.roads, actor)
        )
    # Joining two existing segments can add more than one to the old length.
    if (
        own.roads_left
        and not own.has_longest_road
        and sum(r.owner == actor for r in view.roads) >= 4
    ):
        incumbent = next((p.player_id for p in view.players if p.has_longest_road), None)
        award_edges = []
        for edge in connectable_road_edges(view.board, view.buildings, view.roads, actor):
            roads = (*view.roads, Road(edge, actor))
            lengths = _lengths(view.board, view.buildings, roads, view.players)
            if _holder(lengths, incumbent) == actor:
                award_edges.append(edge)
        options["BUILD_ROAD"] = award_edges
    return {kind: sorted(targets) for kind, targets in options.items() if targets}


def prices(hand, before, bank, ratios, targets):
    available = [b + n - kept for b, n, kept in zip(bank, before, hand, strict=True)]
    options = {}
    for kind in targets:
        cost = PUBLIC_BUILD_COSTS[kind]
        missing = [max(0, needed - n) for n, needed in zip(hand, cost, strict=True)]
        credits = sum(
            max(0, n - needed) // rate for n, needed, rate in zip(hand, cost, ratios, strict=True)
        )
        if credits >= sum(missing) and all(n <= b for n, b in zip(missing, available, strict=True)):
            options[kind] = sum(missing)
    return options


def describe(view, retained, discards):
    before = view.hand
    targets = scoring_builds(view)
    bank = _initial_projection(view).bank_lower
    owned = [b.vertex for b in view.buildings if b.owner == view.player_id]
    ratios = maritime_ratios(board_production(view.board).ports, owned).tolist()
    all_hands = [
        hand for hand in product(*(range(n + 1) for n in before)) if sum(hand) == sum(retained)
    ]
    assert tuple(retained) in all_hands
    stock = prices(retained, before, bank, ratios, targets)
    funded = []
    for hand in all_hands:
        options = prices(hand, before, bank, ratios, targets)
        if options:
            funded.append((hand, options))
    alternative = None
    if not stock and funded:
        # Prefer a two-point award, then fewer exchanges, then minimum displacement.
        hand, options = min(
            funded,
            key=lambda pair: (
                "BUILD_ROAD" not in pair[1],
                min(pair[1].values()),
                sum(abs(a - b) for a, b in zip(pair[0], retained, strict=True)),
                pair[0],
            ),
        )
        alternative = {"hand": list(hand), "builds_with_exchange_counts": options}
    return {
        "version": view.context.version,
        "turn": view.context.turn_number,
        "turn_owner": view.context.turn_owner,
        "own_points": view.own_victory_points,
        "original_hand": list(before),
        "stock_discards": discards,
        "stock_retained": retained,
        "public_bank_lower_before": list(bank),
        "port_rates": ratios,
        "scoring_targets": targets,
        "retained_vector_count": len(all_hands),
        "funded_vectors": len(funded),
        "stock_builds_with_exchange_counts": stock,
        "alternative": alternative,
    }


def audit(original):
    slot = {k: original[k] for k in ("board", "chance", "seat", "field", "layout")}
    first, retained, discards = None, None, []
    outcome = None

    class Observe(ChanceTape):
        def step(self, driver, view, action):
            nonlocal first, retained, outcome
            if (
                outcome is None
                and view.player_id == slot["seat"]
                and action.kind == "DISCARD_RESOURCE"
                and view.own_victory_points >= 4
            ):
                if first is None:
                    first = view
                    retained = list(first.hand)
                    assert len(discards) == 0
                assert (
                    tuple(retained) == view.hand
                    and view.context.turn_number == first.context.turn_number
                )
                assert first.context.version + len(discards) == view.context.version
                retained[RESOURCES.index(action.resource)] -= 1
                discards.append(action.resource)
                if len(discards) == sum(first.hand) // 2:
                    outcome = describe(first, retained, discards)
            return super().step(driver, view, action)

    runner = AGENT["ARENA"]["run_game"]
    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    with (
        patch.dict("sys.modules", {"candidate": stub}),
        patch.dict(runner.__globals__, {"ChanceTape": Observe}),
    ):
        actual, _ = runner(slot, "stock")
    assert AGENT["pack"](actual) == AGENT["pack"](original["stock"])
    assert (first is None) == (outcome is None)
    return {**slot, "stock_trace": actual["trace"], "discard": outcome}


def human_counts():
    source = STUDIES / "tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz"
    events = Counter()
    games = defaultdict(set)
    with gzip.open(source, "rt") as rows:
        header = json.loads(next(rows))
        for g in map(json.loads, rows):
            total = sum(e[0] == "roll" for e in g["events"])
            number = 0
            for e in g["events"]:
                if e[0] == "roll":
                    number += 1
                elif e[0] == "discard":
                    assert len(e) == 2
                    phase = (
                        "first"
                        if 3 * number <= total
                        else "middle"
                        if 3 * number <= 2 * total
                        else "last"
                    )
                    for group in (phase, "all"):
                        events[group] += 1
                        games[group].add(g["id"])
    return {
        "source_games": len(header["games"]),
        "player_discard_events": dict(events),
        "games_with_discard": {group: len(ids) for group, ids in games.items()},
    }


def summary(rows):
    groups = {}
    for field in ("all", "peers", "mixed"):
        sample = [r for r in rows if field == "all" or r["field"] == field]
        cases = [r["discard"] for r in sample if r["discard"]]
        groups[field] = {
            "boards": len(sample),
            "eligible_first_discard": len(cases),
            "stock_kept_scoring_build": sum(
                bool(c["stock_builds_with_exchange_counts"]) for c in cases
            ),
            "any_legal_hand_kept_scoring_build": sum(bool(c["funded_vectors"]) for c in cases),
            "alternative_only_kept_scoring_build": sum(bool(c["alternative"]) for c in cases),
            "distinct_retained_vectors_examined": sum(c["retained_vector_count"] for c in cases),
        }
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    originals = AGENT["archived"]()[:32]
    path = HERE / "result.json"
    if args.check:
        saved = json.loads(path.read_text())
        rows = saved["boards"]
        assert len(rows) == 32
        assert all(
            row["board"] == orig["board"] and row["stock_trace"] == orig["stock"]["trace"]
            for row, orig in zip(rows, originals, strict=True)
        )
        assert saved["groups"] == summary(rows) and saved["champs_s35"] == human_counts()
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(audit, originals))
        saved = {"groups": summary(rows), "champs_s35": human_counts(), "boards": rows}
        path.write_text(json.dumps(saved, indent=2) + "\n")
    print(json.dumps(saved["groups"], indent=2))


if __name__ == "__main__":
    main()
