"""Observe why each equal-award stock road on the shared panel did or did not get priced."""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import funding_study
import study
from completed_funding import CompletedFunding

from colonist_rl.planner.immediate_turn_win import immediate_win_action
from tools.fast_paired_study import _configure_worker, _single_thread_environment


def observe(task):
    decisions = []
    default = CompletedFunding.act

    def record(actor, view):
        move = default(actor, view)
        if (
            not actor.observe_only
            or not actor.menus
            or actor.menus[-1]["version"] != view.context.version
        ):
            return move
        root = actor.menus[-1]
        reasons = []
        if root["own"] >= 7:
            reasons.append("own_at_seven_or_more")
        if root["rival_max"] >= 9:
            reasons.append("rival_at_nine_or_more")
        if not view.players[view.player_id].settlements_left:
            reasons.append("out_of_settlements")
        if actor._finisher.certified_action is move:
            reasons.append("stock_win_proof")
        if immediate_win_action(view) is not None:
            reasons.append("stock_immediate_win")
        if root["pending_funding_steps"]:
            reasons.append("pending_funding_steps")
        if root["status"] == "protected":
            assert reasons
        else:
            assert not reasons
        decisions.append(
            {
                "version": root["version"],
                "turn": root["turn"],
                "stock_edge": root["stock"],
                "score": root["own"],
                "settlement_pieces": view.players[view.player_id].settlements_left,
                "reasons": reasons,
                "stock_marks_funded": root["funding_committed"],
                "revised_status": root["status"],
            }
        )
        return move

    with patch.object(CompletedFunding, "act", record):
        row = funding_study.play(task)
    assert len(decisions) == len(row["menus"])
    return row, {
        "board": row["board"],
        "stock_trace": row["stock"]["trace"],
        "observations": decisions,
    }


def run(do_check, workers):
    path = study.HERE / "shared-guards.json"
    if not do_check:

        def measured_execute(tasks, worker_count):
            rows = []
            guards = []
            with (
                _single_thread_environment(),
                ProcessPoolExecutor(worker_count, initializer=_configure_worker) as pool,
            ):
                for row, receipt in pool.map(observe, tasks):
                    rows.append(row)
                    guards.append(receipt)
                    if len(rows) % 8 == 0:
                        print("Shared changed-menu boards", len(rows), "/", len(tasks), flush=True)
            study.dump(path, guards)
            return rows

        args = ["funding_study.py", "run", "--stage", "shared", "--workers", str(workers)]
        with (
            patch.object(sys, "argv", args),
            patch.object(funding_study, "execute", measured_execute),
        ):
            funding_study.main()
    rows = study.read_rows(study.HERE / "funding-shared-games.jsonl.gz")
    receipts = json.loads(path.read_bytes())
    catalog = {x["board"]: x for x in rows if x["menus"]}
    assert len(receipts) == len(catalog) and {r["board"] for r in receipts} == set(catalog)
    for receipt in receipts:
        row = catalog[receipt["board"]]
        assert receipt["stock_trace"] == row["stock"]["trace"]
        assert [(r["version"], r["revised_status"]) for r in receipt["observations"]] == [
            (m["version"], m["status"]) for m in row["menus"]
        ]
    obs = [o for r in receipts for o in r["observations"]]
    print("Exclusive public guard combinations:", dict(Counter(tuple(o["reasons"]) for o in obs)))
    print(
        "Funded, no pending steps and all other guards clear:",
        sum(o["stock_marks_funded"] and not o["reasons"] for o in obs),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    run(a.mode == "check", a.workers)
