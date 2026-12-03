"""Replay frozen stock games, measure the one-rotation horizon and trace losing boundaries."""

import argparse
import gzip
import hashlib
import json
import runpy
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import ChanceTape

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parents[1]
CONF = STUDIES / "v8-conditional-settlement/arena"
ARENA = runpy.run_path(str(STUDIES / "v8-expansion-choice/arena.py"))
COUNT = 64
PURCHASES = {"BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD", "BUILD_ROAD"}


def pack(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def archived():
    raw = gzip.decompress((CONF / "confirmation-games.jsonl.gz").read_bytes())
    expected = json.loads((CONF / "confirmation-summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == expected["journal_sha256"]
    games = list(map(json.loads, raw.splitlines()))
    assert len(games) == len({r["layout"] for r in games}) == 512
    return games


def players(view):
    return [
        {
            "vp": p.victory_points,
            "resources": p.resource_count,
            "dev": p.development_count,
            "road": p.longest_road,
            "knights": p.played_knights,
            "longest": p.has_longest_road,
            "army": p.has_largest_army,
        }
        for p in view.players
    ]


def record(row):
    slot = {k: row[k] for k in ("board", "seat", "field", "chance", "layout")}
    seat = slot["seat"]
    ends, robber, menus = [], [], []
    terminal = {}

    class Observe(ChanceTape):
        def step(self, driver, view, action):
            ctx = view.context
            if ctx.turn_owner == seat and view.player_id == seat:
                if action.kind == "END_TURN":
                    assert ctx.kind == "PLAY_TURN" and ctx.has_rolled
                    ends.append(
                        {
                            "turn": ctx.turn_number,
                            "players": players(view),
                            "own_total": view.own_victory_points,
                            "referee_actual_vp": list(driver.env._actual_vp()),
                        }
                    )
                if action.kind == "MOVE_ROBBER":
                    victims = {a.partner for a in view.legal_actions if a.partner is not None}
                    same_hex = {
                        a.partner
                        for a in view.legal_actions
                        if a.target == action.target and a.partner is not None
                    }
                    robber.append(
                        {
                            "turn": ctx.turn_number,
                            "version": ctx.version,
                            "tile": action.target,
                            "victim": action.partner,
                            "legal_victims": sorted(victims),
                            "same_hex_victims": sorted(same_hex),
                            "players": players(view),
                        }
                    )
                if (
                    ctx.kind == "PLAY_TURN"
                    and ctx.has_rolled
                    and not ctx.free_roads
                    and action.kind in PURCHASES
                ):
                    options = sorted({a.kind for a in view.legal_actions} & PURCHASES)
                    if len(options) >= 2:
                        menus.append(
                            {
                                "turn": ctx.turn_number,
                                "version": ctx.version,
                                "kind": action.kind,
                                "target": action.target,
                                "options": options,
                            }
                        )
            result = super().step(driver, view, action)
            if result.terminated:
                terminal.update(
                    {
                        "turn": ctx.turn_number,
                        "actor": view.player_id,
                        "turn_owner_before": ctx.turn_owner,
                        "action": action.kind,
                        "target": action.target,
                        "players_before": players(view),
                        "players_after": players(result.observation),
                    }
                )
            return result

    stub = ModuleType("candidate")
    stub.ExpansionChoicePlanner = None
    run = ARENA["run_game"]
    with (
        patch.dict("sys.modules", {"candidate": stub}),
        patch.dict(run.__globals__, {"ChanceTape": Observe}),
    ):
        actual, _ = run(slot, "stock")
    assert pack(actual) == pack(row["stock"])
    assert ends and terminal
    winner = actual["winner"]
    for e in ends:
        assert e["own_total"] == e["referee_actual_vp"][seat]
        for p, score in zip(e["players"], e["referee_actual_vp"], strict=True):
            assert 0 <= score - p["vp"] <= p["dev"]
    assert all(right["turn"] - left["turn"] == 4 for left, right in pairwise(ends))
    if winner != seat:
        assert 0 <= terminal["turn"] - ends[-1]["turn"] <= 3
    last_turn = ends[-1]["turn"]
    return {
        **slot,
        "winner": winner,
        "points": actual["points"],
        "trace": actual["trace"],
        "ends": ends,
        "last_robber": [r for r in robber if r["turn"] == last_turn],
        "last_purchases_with_alternative": [m for m in menus if m["turn"] == last_turn],
        "terminal": terminal,
    }


def measured(rows):
    counts = Counter()
    exposure = Counter()
    finishes = Counter()
    action = Counter()
    score_before = Counter()
    hidden_before = Counter()
    final_options = Counter()
    award = Counter()
    robber_examples = []
    disguised_examples = []
    for row in rows:
        seat, winner = row["seat"], row["winner"]
        counts["boards"] += 1
        lost = winner != seat
        counts["losses"] += lost
        last = row["ends"][-1]
        for e in row["ends"]:
            rivals = [p for i, p in enumerate(e["players"]) if i != seat]
            peak = max(p["vp"] for p in rivals)
            bucket = str(peak) if peak >= 6 else "0–5"
            exposure[bucket] += 1
            finishes[bucket] += e is last and lost
        if not lost:
            continue
        p = last["players"][winner]
        hidden = last["referee_actual_vp"][winner] - p["vp"]
        peak = max(q["vp"] for i, q in enumerate(last["players"]) if i != seat)
        leaders = sum(q["vp"] == peak for i, q in enumerate(last["players"]) if i != seat)
        counts["winner_sole_visible_rival_leader"] += p["vp"] == peak and leaders == 1
        counts["winner_tied_visible_rival_leader"] += p["vp"] == peak and leaders > 1
        counts["winner_behind_visible_rival_leader"] += p["vp"] < peak
        counts["winner_held_hidden_vp"] += hidden > 0
        counts["winner_was_at_least_9_actual"] += last["referee_actual_vp"][winner] >= 9
        counts["winner_below_8_visible_at_least_9_actual"] += (
            p["vp"] < 8 and last["referee_actual_vp"][winner] >= 9
        )
        hidden_before[hidden] += 1
        score_before[p["vp"]] += 1
        terminal = row["terminal"]
        action[terminal["action"]] += 1
        for key in ("longest", "army"):
            award[key + "_on_terminal_move"] += (
                not terminal["players_before"][winner][key]
                and terminal["players_after"][winner][key]
            )
            award[key + "_gained_during_final_rotation"] += (
                not p[key] and terminal["players_after"][winner][key]
            )
        choices = row["last_purchases_with_alternative"]
        counts["last_turn_had_competing_paid_purchase"] += bool(choices)
        final_options.update({m["kind"] for m in choices})
        rs = row["last_robber"]
        counts["last_turn_had_robber"] += bool(rs)
        legal = [r for r in rs if winner in r["legal_victims"]]
        counts["last_robber_turn_had_winner_as_legal_victim"] += bool(legal)
        counts["last_robber_turn_actually_targeted_winner"] += any(
            r["victim"] == winner for r in legal
        )
        skipped = [r for r in legal if r["victim"] != winner]
        counts["last_robber_turn_had_alternative_winner_victim"] += bool(skipped)
        counts["same_hex_alternative_winner_victim"] += any(
            winner in r["same_hex_victims"] for r in skipped
        )
        if skipped and len(robber_examples) < 3:
            robber_examples.append(
                {
                    "board": row["board"],
                    "seat": seat,
                    "winner": winner,
                    "robber": skipped[0],
                    "terminal": terminal,
                    "end": last,
                    "purchases": choices,
                }
            )
        if p["vp"] < peak and len(disguised_examples) < 2:
            disguised_examples.append(
                {
                    "board": row["board"],
                    "seat": seat,
                    "winner": winner,
                    "end": last,
                    "terminal": terminal,
                    "purchases": choices,
                }
            )
    return {
        "counts": counts,
        "all_endturns_by_max_visible_rival": exposure,
        "opponent_wins_before_next_by_max_visible_rival": finishes,
        "winners_visible_vp_at_last_focal_end": score_before,
        "winners_held_hidden_vp": hidden_before,
        "terminal_action": action,
        "awards": award,
        "purchase_kind_with_competing_legal_type_on_loss_boards": final_options,
        "robber_examples": robber_examples,
        "other_public_leader_examples": disguised_examples,
    }


def summary(all_games, rows):
    all_results = {}
    replayed = {}
    for field in ("all", "peers", "mixed"):
        field_games = [r for r in all_games if field in ("all", r["field"])]
        losses = [r for r in field_games if r["stock"]["winner"] != r["seat"]]
        all_results[field] = {
            "boards": len(field_games),
            "wins": len(field_games) - len(losses),
            "final_focal_vp_in_losses": Counter(r["stock"]["points"][r["seat"]] for r in losses),
        }
        replayed[field] = measured([r for r in rows if field in ("all", r["field"])])
    return {"archived": all_results, "replayed": replayed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "score", "replay"))
    args = parser.parse_args()
    games = archived()
    target = HERE / "turns.jsonl.gz"
    if args.mode == "run":
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(3, initializer=_configure_worker) as pool,
        ):
            rows = list(pool.map(record, games[:COUNT]))
        raw = b"".join(pack(r) + b"\n" for r in rows)
        target.write_bytes(gzip.compress(raw, mtime=0))
    else:
        raw = gzip.decompress(target.read_bytes())
        rows = list(map(json.loads, raw.splitlines()))
    assert len(rows) == COUNT and [r["board"] for r in rows] == [r["board"] for r in games[:COUNT]]
    assert Counter((r["seat"], r["field"]) for r in rows) == {
        (s, f): COUNT // 8 for s in range(4) for f in ("peers", "mixed")
    }
    report = json.loads(pack(summary(games, rows)))
    report["journal_sha256"] = hashlib.sha256(raw).hexdigest()
    result = HERE / "summary.json"
    if args.mode == "run":
        result.write_text(json.dumps(report, indent=2) + "\n")
    else:
        assert report == json.loads(result.read_text())
        if args.mode == "replay":
            for expected, previous in zip(rows[:2], games[:2], strict=True):
                assert pack(record(previous)) == pack(expected)
    print(report["replayed"]["all"]["counts"])
