"""Whole-board paired comparisons and descriptive trade and destination outcomes."""

import argparse
import gzip
import hashlib
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
GAMES = HERE.parent / "games"
BOOTSTRAP_SEED = 199203947
ARMS = ("default", "learned", "candidate")
PAIRS = (("learned", "default"), ("candidate", "learned"), ("candidate", "default"))
PAYABLE = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def counts(series):
    return dict(sorted(Counter(series).items()))


def percentile(values, fractions):
    return np.quantile(values, fractions).tolist() if len(values) else None


def board_intervals(board_rows, ratios=False):
    """Resample complete physical boards. Recompute ratio denominators on each draw."""
    array = np.asarray(board_rows, dtype=float)
    if len(array) < 2:
        return None
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    sampled = []
    for _ in range(20):
        indices = rng.integers(len(array), size=(1000, len(array)))
        totals = array[indices].sum(axis=1)
        if ratios:
            nonempty = totals[:, 1] > 0
            values = totals[nonempty, 0] / totals[nonempty, 1]
        else:
            values = totals / len(array)
        sampled.extend(values)
    if not sampled:
        return None
    endpoints = percentile(sampled, [0.05 / 6, 0.025, 0.975, 1 - 0.05 / 6])
    return {"ci95": endpoints[1:3], "bonferroni_ci": [endpoints[0], endpoints[3]]}


def first_difference(row, left, right):
    """Both policies saw the same warm game state up to their first changed offer."""
    a, b = row["arms"][left], row["arms"][right]
    assert a["first_target"] == b["first_target"]
    assert a["setup"] == b["setup"] and a["opening_targets"] == b["opening_targets"]
    rolls_a, rolls_b = a["rolls"], b["rolls"]
    shared = min(len(rolls_a), len(rolls_b))
    assert shared and rolls_a[:shared] == rolls_b[:shared]
    for x, y in itertools.zip_longest(a["windows"], b["windows"]):
        assert x and y, ("earlier path diverged", row["board"], row["seat"], left, right)
        assert all(
            x.get(k) == y.get(k)
            for k in ("turn", "prefix", "protected", "plan_target", "plan_route")
        )
        if x["sent"] != y["sent"]:
            assert not x["protected"]
            return x, y
        assert all(x.get(k) == y.get(k) for k in ("accepted", "first_paid", "first_paid_target"))
    assert a["trace"] == b["trace"] and a["winner"] == b["winner"]
    return None


def compact_window(window):
    return {
        k: window[k]
        for k in (
            "turn",
            "prefix",
            "sent",
            "protected",
            "fallback",
            "plan_target",
            "plan_route",
            "hand",
            "own_points",
            "recipient_points",
            "accepted",
            "first_paid",
            "first_paid_target",
        )
        if k in window
    }


def compare_changes(rows, left, right):
    tally = Counter()
    first = first_accepted = first_unconverted = None
    responder = {name: Counter() for name in (left, right)}
    for row in rows:
        pair = first_difference(row, left, right)
        if pair is None:
            tally["identical_games"] += 1
            continue
        tally["different_games"] += 1
        record = {
            "board": row["board"],
            "seat": row["seat"],
            "turn": pair[0]["turn"],
            "history": pair[0]["prefix"],
            "arms": {},
        }
        for arm, w in zip((left, right), pair, strict=True):
            run = row["arms"][arm]
            rec = compact_window(w)
            rec.update(winner=run["winner"], trace=run["trace"])
            record["arms"][arm] = rec
            if w["sent"] is None:
                responder[arm]["passed"] += 1
                continue
            accepted = w.get("accepted") is True
            responder[arm]["accepted" if accepted else "declined"] += 1
            if accepted:
                responder[arm]["paid_" + (w.get("first_paid") or "NONE")] += 1
        if first is None:
            first = record
        if first_accepted is None and any(w.get("accepted") for w in pair):
            first_accepted = record
        if first_unconverted is None and pair[0].get("accepted") and not pair[0].get("first_paid"):
            first_unconverted = record
    return dict(
        **tally,
        first=first,
        first_accepted=first_accepted,
        first_unconverted=first_unconverted,
        first_replies={k: dict(v) for k, v in responder.items()},
    )


def contrast(rows, left, right):
    by_board = defaultdict(list)
    joint = Counter()
    for row in rows:
        x = int(row["arms"][left]["won"])
        y = int(row["arms"][right]["won"])
        by_board[row["board"]].append(x - y)
        joint[x, y] += 1
    seats_per_board = {len(diff) for diff in by_board.values()}
    assert seats_per_board in ({4}, {1})
    means = [np.mean(by_board[b]) for b in sorted(by_board)]
    return {
        "games_per_arm": len(rows),
        "boards": len(means),
        "wins": [joint[1, 0] + joint[1, 1], joint[0, 1] + joint[1, 1]],
        "joint": {
            "left_only": joint[1, 0],
            "right_only": joint[0, 1],
            "both": joint[1, 1],
            "neither": joint[0, 0],
        },
        "delta": float(np.mean(means)),
        "whole_board": board_intervals(means),
    }


def destination_contrast(rows, left, right):
    by_board = defaultdict(lambda: [0, 0])
    for r in rows:
        a, b = (r["arms"][n] for n in (left, right))
        assert a["first_target"] == b["first_target"]
        block = by_board[r["board"]]
        if a["first_target"] is not None:
            block[0] += int(a["first_target_turn"] is not None) - int(
                b["first_target_turn"] is not None
            )
            block[1] += 1
    arr = [by_board[b] for b in sorted(by_board)]
    margin, available = np.asarray(arr).sum(axis=0)
    return {
        "named_assignments": int(available),
        "margin": int(margin),
        "delta": float(margin / available) if available else None,
        "whole_board": board_intervals(arr, ratios=True),
    }


def offer_statistics(rows, name):
    windows, trades, added, purchases = [], [], [], Counter()
    plans = Counter()
    route_delay = defaultdict(list)
    reached, targets = [], []
    claimed_in_setup = 0
    total_turns = []
    first_purchase_turns = []
    first_purchase_kinds = Counter()
    for r in rows:
        run = r["arms"][name]
        total_turns.append(run["turns"])
        if run["paid_builds"]:
            turn, kind, _ = run["paid_builds"][0]
            first_purchase_turns.append(turn)
            first_purchase_kinds[kind] += 1
        if run["first_target"] is not None:
            targets.append(run["first_target"])
            setup_settlements = [
                v
                for seat, kind, v in run["setup"]
                if seat == r["seat"] and kind == "BUILD_SETTLEMENT"
            ]
            assert len(setup_settlements) == 2
            claimed_in_setup += setup_settlements[1] == run["first_target"]
        arrival = run["first_target_turn"]
        if arrival is not None:
            reached.append(arrival)
        for w in run["windows"]:
            windows.append(w["ms"])
            if not w["sent"]:
                continue
            trades.append(w["accepted"])
            if w["protected"]:
                continue
            added.append(w["accepted"])
            if not w["accepted"]:
                continue
            kind = w.get("first_paid") or "NONE"
            purchases[kind] += 1
            if kind != "BUILD_ROAD":
                continue
            plans["road_first"] += 1
            route, target = w["plan_route"], w["plan_target"]
            if target is None:
                plans["without_preoffer_target"] += 1
                continue
            plans["with_preoffer_target"] += 1
            connected = bool(route and w["first_paid_target"] == route[0])
            arrival_turns = [
                turn
                for turn, kind, site in run["paid_builds"]
                if kind == "BUILD_SETTLEMENT" and site == target and turn >= w["turn"]
            ]
            arrived = bool(arrival_turns)
            group = "first_planned_edge" if connected else "other_road"
            plans[group] += 1
            plans[group + "_then_settled_target"] += int(arrived)
            if arrived:
                route_delay[group].append(min(arrival_turns) - w["turn"])
    return {
        "games": len(rows),
        "wins": sum(r["arms"][name]["won"] for r in rows),
        "proposal_windows": len(windows),
        "sent": len(trades),
        "accepted": sum(trades),
        "fallback_sent": len(added),
        "fallback_accepted": sum(added),
        "fallback_first_paid": dict(sorted(purchases.items())),
        "paid_road_followthrough": dict(plans),
        "turns_from_accepted_offer_to_settled_route_target_p25_p50_p75": {
            k: percentile(v, [0.25, 0.5, 0.75]) for k, v in sorted(route_delay.items())
        },
        "proposal_ms_p50_p95": percentile(windows, [0.5, 0.95]),
        "first_paid_build": {
            "by_kind": dict(sorted(first_purchase_kinds.items())),
            "never_bought": len(rows) - len(first_purchase_turns),
            "global_turn_p25_p50_p75": percentile(first_purchase_turns, [0.25, 0.5, 0.75]),
        },
        "all_terminal_turns_p25_p50_p75": percentile(total_turns, [0.25, 0.5, 0.75]),
        "first_destination": {
            "unnamed": len(rows) - len(targets),
            "named": len(targets),
            "reached": len(reached),
            "reached_including_setup": len(reached) + claimed_in_setup,
            "acquired_as_second_setup_settlement": claimed_in_setup,
            "named_unreached_by_paid_build": len(targets) - len(reached),
            "named_never_occupied_by_focal": len(targets) - len(reached) - claimed_in_setup,
            "reached_turn_p25_p50_p75": percentile(reached, [0.25, 0.5, 0.75]),
            "reached_by_global_turn": {
                str(t): sum(time <= t for time in reached) for t in (20, 40, 80)
            },
        },
    }


def study(panel, rows):
    lineups = sorted({tuple(sorted(r["clockwise"])) for r in rows})
    results = {
        "panel": panel,
        "boards": len({r["board"] for r in rows}),
        "games_per_arm": len(rows),
        "bootstrap_seed": BOOTSTRAP_SEED,
        "bootstrap_draws": 20000,
        "arms": {k: offer_statistics(rows, k) for k in ARMS},
        "comparisons": {},
    }
    for a, b in PAIRS:
        value = contrast(rows, a, b)
        value.update(
            {
                "by_seat": [contrast([r for r in rows if r["seat"] == s], a, b) for s in range(4)],
                "by_lineup": {
                    "+".join(lineup): contrast(
                        [r for r in rows if tuple(sorted(r["clockwise"])) == lineup], a, b
                    )
                    for lineup in lineups
                },
                "first_offers": compare_changes(rows, a, b),
                "first_destination_reached": destination_contrast(rows, a, b),
            }
        )
        results["comparisons"][f"{a}_minus_{b}"] = value
    return results


def load(panel):
    p = GAMES / panel / "cases.jsonl.gz"
    with gzip.open(p, "rt") as f:
        rows = sorted(map(json.loads, f), key=lambda r: (r["board"], r["seat"]))
    return rows


def main(panel):
    rows = load(panel)
    out = study(panel, rows)
    out["cases_sha256"] = sha(GAMES / panel / "cases.jsonl.gz")
    path = HERE / f"{panel}.json"
    path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(
        f"{panel} {len(rows)} matched assignments", {k: v["wins"] for k, v in out["arms"].items()}
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("panel", choices=["smoke", "development", "pilot", "confirmation"])
    main(ap.parse_args().panel)
