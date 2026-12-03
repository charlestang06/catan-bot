"""Check a same-hex robber intervention driven by championship finish frequencies."""

import argparse
import json
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from unittest.mock import patch

from screen import HERE, STRATA, archived, report, run_board

from tools.fast_paired_study import _configure_worker, _single_thread_environment


@lru_cache(maxsize=1)
def predictor():
    return runpy.run_path(str(HERE.parent / "transfer.py"))["fit_human"]()


def choice(view, stock):
    if stock.partner is None:
        return "other", stock
    odds = {
        p.player_id: predictor()(p.victory_points, p.development_count)[1]
        for p in view.players
        if p.player_id != view.player_id
    }
    highest = max(odds.values())
    targets = [seat for seat, value in odds.items() if value == highest]
    if len(targets) != 1 or highest < 0.10 or highest - odds[stock.partner] < 0.05:
        return "other", stock
    [target] = targets
    if not next(p.resource_count for p in view.players if p.player_id == target):
        return "score_gap", stock
    legal = [a for a in view.legal_actions if a.kind == "MOVE_ROBBER" and a.partner == target]
    if not legal:
        return "score_gap", stock
    same = [a for a in legal if a.target == stock.target]
    if not same:
        return "legal_target", stock
    assert len(same) == 1
    return "eligible", same[0]


def collect(row):
    with patch.dict(run_board.__globals__, {"choice": choice}):
        return run_board(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "check"))
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    path = HERE / "human-screen.json"
    schedule = archived()[384:512]
    assert Counter((r["seat"], r["field"]) for r in schedule) == dict.fromkeys(STRATA, 16)
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(args.workers, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(collect, schedule))
    else:
        rows = json.loads(path.read_bytes())["games"]
    assert [r["board"] for r in rows] == [r["board"] for r in schedule]
    panels = report(rows)
    for row in rows:
        if (root := row["root"]) is not None:
            assert (
                root["stock_hex"] == root["target_hex"]
                and root["stock_victim"] != root["target_victim"]
            )
    result = {"games": rows, "panels": panels}
    if args.mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(json.dumps(panels["all"]))


if __name__ == "__main__":
    main()
