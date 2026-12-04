"""Audit each forecast on the fresh boards where a card could actually be played."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from payout import MONO, evaluate, menu
from study import ARENA, HERE, SLOT, compact, native, records

from colonist_rl.planner import PlannerPolicy
from tools.fast_paired_study import _configure_worker, _single_thread_environment


class StockCensus(PlannerPolicy):
    def __init__(self):
        super().__init__()
        self.evidence = []

    def act(self, view):
        stock = super().act(view)
        if menu(view):
            move, values = evaluate(view, stock, self, diagnostic=True)
            self.evidence.append(
                {
                    "version": view.context.version,
                    "turn": view.context.turn_number,
                    "stock": [stock.kind, stock.resource],
                    "chosen": [move.kind, move.resource],
                    "forecast": values,
                }
            )
        return stock


def replay(row):
    scorer = StockCensus()
    game, _ = native({k: row[k] for k in SLOT}, scorer)
    assert compact(game) == row["stock"]
    if row["root"] is None:
        assert all(x["stock"] == x["chosen"] for x in scorer.evidence)
        assert len(scorer.evidence) == sum(row["menus"].values())
    return {
        "board": row["board"],
        "seat": row["seat"],
        "field": row["field"],
        "trace": game["trace"],
        "evidence": scorer.evidence,
    }


def report(cases):
    counts = Counter()
    margins = []
    for r in cases:
        for choice in r["evidence"]:
            before, call = choice["stock"]
            f = choice["forecast"]
            if f["reason"] == "eligible":
                other = max((v["value"], k) for k, v in f["options"].items() if k != call)
                baseline = f["options"][call]["value"] if before == MONO else f["hold"]["value"]
                premium = 0.65 if before == "END_TURN" else 0.0
                margins.append(
                    {
                        "board": r["board"],
                        "version": choice["version"],
                        "stock": choice["stock"],
                        "alternative": other[1],
                        "raw_difference": round(other[0] - baseline, 6),
                        "after_hold_premium": round(other[0] - baseline - premium, 6),
                    }
                )
            if f["reason"] != "eligible":
                counts[f["reason"]] += 1
            elif before == MONO:
                if f["best_declaration"] == call:
                    counts["stock_is_best_declaration"] += 1
                elif choice["stock"] == choice["chosen"]:
                    counts["different_best_below_margin"] += 1
                else:
                    counts["different_declaration_selected"] += 1
            elif choice["stock"] == choice["chosen"]:
                counts["kept_card_on_stock_end_turn"] += 1
            else:
                counts["played_before_stock_pass"] += 1
    return {
        "independent_boards": len(cases),
        "menu_decisions": dict(counts),
        "menu_advantages": margins,
        "positive_other_pre_margin": sum(m["after_hold_premium"] > 0 for m in margins),
        "positive_other_before_hold_premium": sum(m["raw_difference"] > 0 for m in margins),
        "largest_alternative_advantage": max(
            (m["after_hold_premium"] for m in margins), default=None
        ),
        "cases": cases,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    rows = [r for r in records(HERE / "screen-games.jsonl.gz") if r["menus"]]
    path = HERE / "opportunities.json"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            data = list(pool.map(replay, rows))
        ARENA["dump"](path, report(data))
    recorded = json.loads(path.read_bytes())
    assert [r["board"] for r in recorded["cases"]] == [r["board"] for r in rows]
    assert recorded == report(recorded["cases"])
    print(recorded["menu_decisions"])
