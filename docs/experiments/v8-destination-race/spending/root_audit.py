"""Verify repaired public root transitions against native purchases and count filter exits."""

import argparse
import ast
import inspect
import json
import textwrap
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import CodeType, FunctionType
from unittest.mock import patch

import player
from repair import ARENA, project

from colonist_rl.planner.funding import _after_spending
from tools.fast_paired_study import _configure_worker, _single_thread_environment

HERE = Path(__file__).resolve().parent


def instrument(counters):
    # Count conditions without changing their expression or replacement return.
    raw, _base = inspect.getsourcelines(player.Spending.compare)
    tree = ast.parse(textwrap.dedent("".join(raw)))
    reasons = {
        "if not threat:": "no_rival_geometry",
        "if not possible:": "no_own_site",
        "if not vulnerable:": "no_overlap",
        "if root is None:": "stock_root_rejected",
        "if projected is None:": "funded_continuation_unsupported",
        "if score + int(stock.kind == BUY) >= race.target:": "protect_possible_finish",
        "if not keep:": "already_closed_or_still_fundable",
        "if len(stock_sites) > 1:": "stock_buys_two_sites",
        "if not paths:": "no_competing_funded_route",
    }
    found = set()

    class Mark(ast.NodeTransformer):
        def visit_If(self, node):
            self.generic_visit(node)
            line = raw[node.lineno - 1].strip()
            if line in reasons:
                label = reasons[line]
                found.add(label)
                call = ast.Expr(
                    value=ast.Call(
                        func=ast.Name(id="note", ctx=ast.Load()),
                        args=[ast.Constant(label)],
                        keywords=[],
                    )
                )
                node.body.insert(0, call)
            return node

    transformed = Mark().visit(tree)
    assert len(found) == len(reasons)
    context = dict(player.Spending.compare.__globals__)
    context["note"] = lambda label: counters.update([label])
    unit = compile(
        ast.fix_missing_locations(transformed), inspect.getfile(player.Spending.compare), "exec"
    )
    (method,) = (
        entry
        for entry in unit.co_consts
        if isinstance(entry, CodeType) and entry.co_name == "compare"
    )
    return FunctionType(method, context), context


def one(slot):
    counts = Counter()
    failures = []
    receipt = {}
    examples = []
    checker, context = instrument(counts)
    original_checks = Counter()
    uncorrected, _old_context = instrument(original_checks)

    def quote_root(race, action):
        previous = _after_spending(race, action)
        repaired = project(race, action)
        if action.kind not in ("END_TURN", "BUY_DEVELOPMENT_CARD"):
            counts["eligible_build_or_exchange"] += 1
            if previous is None and repaired is not None:
                counts["previous_root_rejected_repaired"] += 1
                label = "recovered"
            elif repaired is None:
                counts["strict_failed"] += 1
                label = "still_failed"
            else:
                label = "both"
            if repaired is not None:
                state, holder = repaired
                receipt[race.view.context.version] = (
                    state,
                    holder,
                    label,
                    race.view.own_victory_points,
                    race.points(state, holder),
                    action,
                )
        return repaired

    context["_after_spending"] = quote_root

    class Probe(player.Spending):
        def compare(self, view, stock):
            old = uncorrected(self, view, stock)
            new = checker(self, view, stock)
            counts["natural_eligible_compare"] += 1
            for name, choice in (("old", old), ("repaired", new)):
                if choice:
                    counts[name + "_has_quote"] += 1
                    counts[name + "_switches"] += bool(choice[1])
            if new and len(examples) < 4:
                examples.append(new[0])
            # Stay on the reference even if the repaired policy would switch so
            # the census includes all later naturally reached purchase menus.

    class Record(ARENA.ARENA["ChanceTape"]):
        def step(self, driver, view, action):
            result = super().step(driver, view, action)
            if view.player_id == slot["seat"] and view.context.version in receipt:
                state, holder, label, old_score, score, stock = receipt.pop(view.context.version)
                after = result.observation
                p = after.players[slot["seat"]]
                expected = {
                    "hand": list(state.hand),
                    "buildings": state.buildings,
                    "roads": state.roads,
                    "road_pieces": state.roads_left,
                    "settlement_pieces": state.settlements_left,
                    "city_pieces": state.cities_left,
                    "holder": holder,
                    "score_gain": score - old_score,
                }
                observed = {
                    "hand": list(driver.env._hand(slot["seat"])),
                    "buildings": after.buildings,
                    "roads": after.roads,
                    "road_pieces": p.roads_left,
                    "settlement_pieces": p.settlements_left,
                    "city_pieces": p.cities_left,
                    "holder": next(
                        (q.player_id for q in after.players if q.has_longest_road), None
                    ),
                    "score_gain": p.victory_points - view.players[slot["seat"]].victory_points,
                }
                assert action == stock
                differences = [k for k in expected if expected[k] != observed[k]]
                if differences:
                    failures.append([view.context.version, label, action.kind, differences])
                counts["native_root_checked"] += 1
            return result

    class Passive(Probe):
        def __init__(self):
            super().__init__(passive=True)

    with patch.dict(ARENA.ARENA, {"ChanceTape": Record}):
        native, _, _ = ARENA.game(slot, Passive())
    assert not receipt
    return {
        **slot,
        "stock": ARENA.result(native),
        "counts": dict(counts),
        "old_filter": dict(original_checks),
        "mismatches": failures,
        "quoted_examples": examples,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    source = ARENA.read_rows(HERE / "screen-games.jsonl.gz")
    # First two independent physical boards per field/seat cell.
    subset = source[:16]
    slots = [{k: r[k] for k in ARENA.SLOT} for r in subset]
    path = HERE / "root-audit.json"
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
    ):
        rows = list(pool.map(one, slots))
    assert all(r["stock"] == o["stock"] for r, o in zip(rows, subset, strict=True))
    data = {
        "boards": len(rows),
        "corrected_counts": dict(sum((Counter(r["counts"]) for r in rows), Counter())),
        "original_exits": dict(sum((Counter(r["old_filter"]) for r in rows), Counter())),
        "rows": rows,
    }
    if args.mode == "run":
        ARENA.dump(path, data)
    else:
        assert ARENA.encode(data) == ARENA.encode(json.loads(path.read_bytes()))
    print(
        data["corrected_counts"],
        data["original_exits"],
        "mismatches",
        sum(len(r["mismatches"]) for r in rows),
    )


if __name__ == "__main__":
    main()
