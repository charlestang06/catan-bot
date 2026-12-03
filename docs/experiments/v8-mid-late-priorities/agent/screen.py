"""Screen the once-per-game public robber intervention on 64 disjoint archive slots."""

import argparse
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from types import ModuleType
from unittest.mock import patch

from audit import ARENA, HERE, archived, pack, players

from colonist_rl.planner.robber_policy import score_robber_actions
from tools.fast_paired_study import _configure_worker, _single_thread_environment

SEED = 8791703
STRATA = [(s, f) for s in range(4) for f in ("peers", "mixed")]


def choice(view, stock):
    me = view.player_id
    rivals = [p for p in view.players if p.player_id != me]
    best = max(p.victory_points for p in rivals)
    leaders = [p.player_id for p in rivals if p.victory_points == best]
    if best < 8 or stock.partner is None or len(leaders) != 1:
        return "other", stock
    target = leaders[0]
    if best - view.players[stock.partner].victory_points < 2:
        return "other", stock
    legal = [a for a in view.legal_actions if a.kind == "MOVE_ROBBER" and a.partner == target]
    if not legal or not view.players[target].resource_count:
        return "score_gap", stock
    same_hex = [a for a in legal if a.target == stock.target]
    if same_hex:
        assert len(same_hex) == 1
        return "eligible", same_hex[0]
    if best < 9 or (view.context.turn_owner + 1) % 4 != target:
        return "legal_target", stock
    allowed = [(a, score) for a, score in score_robber_actions(view) if a.partner == target]
    return "eligible", max(allowed, key=lambda pair: pair[1])[0]


def run_board(row):
    slot = {k: row[k] for k in ("board", "seat", "field", "chance", "layout")}
    seat = slot["seat"]
    stages = Counter()
    first = []
    run = ARENA["run_game"]
    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None

    class Inspect(ARENA["PlannerPolicy"]):
        def act(self, view):
            stock = super().act(view)
            if view.player_id != seat or stock.kind != "MOVE_ROBBER":
                return stock
            stage, alt = choice(view, stock)
            stages[stage] += 1
            if alt is not stock and not first:
                first.append(
                    {
                        "version": view.context.version,
                        "turn": view.context.turn_number,
                        "stock_hex": stock.target,
                        "stock_victim": stock.partner,
                        "target_hex": alt.target,
                        "target_victim": alt.partner,
                        "players": players(view),
                    }
                )
            return stock

    with patch.dict("sys.modules", {"candidate": stub}):
        with patch.dict(run.__globals__, {"PlannerPolicy": Inspect}):
            stockrow, events = run(slot, "stock")
        assert pack(stockrow) == pack(row["stock"])
        base = {
            **slot,
            "stages": stages,
            "root": first[0] if first else None,
            "stock_winner": stockrow["winner"],
            "stock_points": stockrow["points"],
            "stock_terminal": stockrow["turn"],
            "stock_trace": stockrow["trace"],
            "changed_winner": stockrow["winner"],
            "changed_points": stockrow["points"],
            "changed_terminal": stockrow["turn"],
            "changed_trace": stockrow["trace"],
        }
        if not first:
            return base
        hits = []
        root = first[0]

        class PublicChange(ARENA["PlannerPolicy"]):
            def act(self, view):
                incumbent = super().act(view)
                if view.player_id != seat or hits or incumbent.kind != "MOVE_ROBBER":
                    return incumbent
                _, change = choice(view, incumbent)
                if change is not incumbent:
                    hits.append(view.context.version)
                return change

        with patch.dict(run.__globals__, {"PlannerPolicy": PublicChange}):
            altrow, alt_events = run(slot, "stock")
        assert hits == [root["version"]]
        assert stockrow["deck"] == altrow["deck"]
        assert all(a == b for a, b in zip(stockrow["rolls"], altrow["rolls"]))
        before, after = next((a, b) for a, b in zip(events, alt_events) if a != b)
        assert before[:4] == after[:4] == [root["version"], root["turn"], seat, "act"]
        assert (before[4]["target"], before[4]["partner"]) == (
            root["stock_hex"],
            root["stock_victim"],
        )
        assert (after[4]["target"], after[4]["partner"]) == (
            root["target_hex"],
            root["target_victim"],
        )
        return {
            **base,
            "changed_winner": altrow["winner"],
            "changed_points": altrow["points"],
            "changed_terminal": altrow["turn"],
            "changed_trace": altrow["trace"],
        }


def report(rows):
    all_groups = {}
    for field in ("all", "peers", "mixed"):
        group = [r for r in rows if field in ("all", r["field"])]
        counts = Counter()
        strata = {}
        for r in group:
            seat, winner = r["seat"], r["stock_winner"]
            stock, changed = winner == seat, r["changed_winner"] == seat
            counts.update(
                {
                    "games": 1,
                    "stock_wins": stock,
                    "changed_wins": changed,
                    "wins_gained": changed and not stock,
                    "wins_lost": stock and not changed,
                }
            )
            strata.setdefault((seat, r["field"]), []).append(int(changed) - int(stock))
            for stage, accepted in (
                ("robber", ("other", "score_gap", "legal_target", "eligible")),
                ("score_gap", ("score_gap", "legal_target", "eligible")),
                ("legal_target", ("legal_target", "eligible")),
                ("eligible", ("eligible",)),
            ):
                n = sum(r["stages"].get(k, 0) for k in accepted)
                counts[stage + "_moves"] += n
                counts[stage + "_games"] += n > 0
            d = r["root"]
            if d is None:
                continue
            counts["changed_games"] += r["stock_trace"] != r["changed_trace"]
            counts["changed_hex"] += d["stock_hex"] != d["target_hex"]
            counts["new_target_won_stock"] += d["target_victim"] == winner
            counts["old_victim_won_stock"] += d["stock_victim"] == winner
            counts["neither_victim_won_stock"] += winner not in (
                d["stock_victim"],
                d["target_victim"],
            )
            counts["new_target_won_stock_before_next"] += (
                d["target_victim"] == winner and r["stock_terminal"] < d["turn"] + 4
            )
            counts["new_target_won_changed_before_next"] += (
                d["target_victim"] == r["changed_winner"] and r["changed_terminal"] < d["turn"] + 4
            )
        rng = random.Random(SEED)
        trials = sorted(
            100 * sum(sum(rng.choices(arr, k=len(arr))) for arr in strata.values()) / len(group)
            for _ in range(10_000)
        )
        all_groups[field] = {
            "counts": counts,
            "delta_pp": 100 * (counts["wins_gained"] - counts["wins_lost"]) / len(group),
            "ci95_pp": [trials[249], trials[9749]],
        }
    return all_groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "score"))
    args = parser.parse_args()
    dest = HERE / "screen.json"
    schedule = archived()[64:128]
    assert Counter((r["seat"], r["field"]) for r in schedule) == dict.fromkeys(STRATA, 8)
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(3, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(run_board, schedule))
    else:
        rows = json.loads(dest.read_text())["games"]
    assert [r["board"] for r in rows] == [r["board"] for r in schedule]
    result = {"games": rows, "panels": report(rows)}
    if args.mode == "run":
        dest.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert json.loads(dest.read_text()) == result
    print(json.dumps(result["panels"]))
