"""Score public race-to-ten facts and cross-validate a turn-start threat estimate."""

import argparse
import gzip
import hashlib
import json
import math
import runpy
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1] / "tournament-replays-2026-12-02"
SOURCE = ARCHIVE / "data/champs-s35-d1.jsonl.gz"
SETUP_BOUNDARY = runpy.run_path(str(ARCHIVE / "report/elite-analysis/events.py"))["_setup_boundary"]
AWARDS = ("longest_road", "largest_army")
SEATS = (1, 2, 3, 4)
EXAMPLES = {"-Nrh7A9kxQSt88rq1DCn", "-Nrg5w_CLC55Jqn-CeoZ"}


def public_scores(buildings, holders):
    return tuple(buildings[s] + 2 * sum(owner == s for owner in holders.values()) for s in SEATS)


def race(start, winner):
    own = start[winner - 1]
    rivals = [p for s, p in zip(SEATS, start, strict=True) if s != winner]
    return {
        "at_most_seven_visible": own <= 7,
        "below_visible_lead": own < max(rivals),
        "at_least_two_behind": own + 2 <= max(rivals),
    }


def trace(game):
    events = game["events"]
    boundary = SETUP_BOUNDARY(events)
    assert boundary is not None
    seats = dict(game["scoresBySeat"])
    winner = game["winner"]
    assert set(seats) == set(SEATS) and seats[winner] == max(seats.values()) >= 10
    buildings, held, knights = Counter(dict.fromkeys(SEATS, 2)), Counter(), Counter()
    holders = {}
    awards = []
    starts = []
    score_changes = []
    first_seven = None
    thresholds = {5: {}, 7: {}}
    road_may_be_neutral = False
    next_actor = 1
    for i in range(boundary, len(events)):
        e = events[i]
        if next_actor is not None:
            points = public_scores(buildings, holders)
            starts.append(
                {
                    "index": i,
                    "actor": next_actor,
                    "visible": points,
                    "cards": tuple(held[s] for s in SEATS),
                    "possible_neutral_holder": holders.get("longest_road")
                    if road_may_be_neutral
                    else None,
                }
            )
            next_actor = None
        kind = e[0]
        if kind == "bank_shortage":
            continue
        s = e[1]
        if kind in ("roll", "end", "build", "buy_dev", "play_dev"):
            assert s == starts[-1]["actor"]
        before = public_scores(buildings, holders)
        if kind == "build" and e[2] in ("settlement", "city"):
            buildings[s] += 1
            if e[2] == "settlement" and holders.get("longest_road") not in (None, s):
                road_may_be_neutral = True
        elif kind == "buy_dev":
            held[s] += 1
        elif kind == "play_dev":
            held[s] -= 1
            assert held[s] >= 0
            if e[2] == "knight":
                knights[s] += 1
        elif kind in AWARDS:
            previous = holders.get(kind)
            assert previous != s
            if kind == "longest_road":
                assert events[i - 1] in (["build", s, "road"], ["build", s, "settlement"])
                road_may_be_neutral = False
            else:
                assert events[i - 1] == ["play_dev", s, "knight"] and knights[s] >= 3
                if previous is not None:
                    assert knights[s] > knights[previous]
            awards.append(
                {
                    "event": i,
                    "kind": kind,
                    "from": previous,
                    "to": s,
                    "visible_before": before[s - 1],
                }
            )
            holders[kind] = s
        elif kind == "end":
            next_actor = s % 4 + 1
        after = public_scores(buildings, holders)
        if before != after:
            score_changes.append(i)
            for cutoff, entries in thresholds.items():
                if s not in entries and before[s - 1] < cutoff <= after[s - 1]:
                    entries[s] = {
                        "event": i,
                        "action": kind if kind in AWARDS else e[2],
                        "held_awards": sorted(a for a, h in holders.items() if h == s),
                    }
            if first_seven is None and max(after) >= 7:
                assert max(before) < 7 and after[s - 1] >= 7
                first_seven = s
    assert starts[-1]["actor"] == winner and next_actor is None and first_seven is not None
    final = public_scores(buildings, holders)
    last = starts[-1]
    final_residual = {s: seats[s] - final[s - 1] for s in SEATS}
    assert (
        all(0 <= final_residual[s] <= held[s] for s in SEATS) and sum(final_residual.values()) <= 5
    )
    maybe_holder = holders.get("longest_road") if road_may_be_neutral else None
    neutral_final_feasible = (
        maybe_holder is not None
        and final_residual[maybe_holder] + 2 <= held[maybe_holder]
        and sum(final_residual.values()) + 2 <= 5
    )
    alternatives = [last["visible"]]
    if last["possible_neutral_holder"] is not None:
        old = last["possible_neutral_holder"]
        alternatives.append(
            tuple(n - 2 * (s == old) for s, n in zip(SEATS, last["visible"], strict=True))
        )
    races = [race(p, winner) for p in alternatives]
    end_awards = [event["kind"] for event in awards if event["event"] >= last["index"]]
    assert all(event["to"] == winner for event in awards if event["event"] >= last["index"])
    metrics = {
        "game": game["id"],
        "winner": winner,
        "starts": len(starts),
        "public_score_changes": len(score_changes),
        "reached_seven_first": first_seven,
        "winner_start_score": last["visible"][winner - 1],
        "winner_start_cards": last["cards"][winner - 1],
        "winning_turn_awards": end_awards,
        "winning_turn_race": {
            key: [
                int(races[0][key]),
                int(all(r[key] for r in races)),
                int(any(r[key] for r in races)),
            ]
            for key in races[0]
        },
        "winning_turn_start_ambiguous_holder": last["possible_neutral_holder"],
        "winner_final_visible": final[winner - 1],
        "winner_terminal_residual": final_residual[winner],
        "terminal_public": final,
        "terminal_residual_by_seat": list(final_residual.values()),
        "terminal_unplayed_by_seat": [held[s] for s in SEATS],
        "neutral_terminal_compatible": neutral_final_feasible,
        "winner_would_lose_road_in_neutral_terminal": neutral_final_feasible
        and maybe_holder == winner,
        "awards": awards,
        "first_crossings": thresholds,
        "winner_ending_awards": sorted(kind for kind, seat in holders.items() if seat == winner),
    }
    example = None
    if game["id"] in EXAMPLES:
        example = {
            "game": game["id"],
            "winner": winner,
            "one_based_normal_turn": len(starts),
            "point_order_seats_1_to_4": last["visible"],
            "start_unplayed_cards": last["cards"],
            "possible_neutral_holder": last["possible_neutral_holder"],
            "terminal_seat_scores": [seats[s] for s in SEATS],
            "terminal_visible": final,
            "awards": awards,
            "last_turn": list(enumerate(events[last["index"] :], start=last["index"])),
        }
    turns = [
        (r["visible"][r["actor"] - 1], r["cards"][r["actor"] - 1], int(i == len(starts) - 1))
        for i, r in enumerate(starts)
    ]
    return metrics, turns, example


def risk_benchmark(games):
    """Each prediction reads other games' frequencies and its own pre-action covariates."""
    score_all, group_all = Counter(), Counter()
    tables = []
    for game in games:
        scores, groups = Counter(), Counter()
        for visible, cards, outcome in game:
            scores[min(visible, 9), outcome] += 1
            groups[min(visible, 9), min(cards, 3), outcome] += 1
        tables.append((scores, groups))
        score_all.update(scores)
        group_all.update(groups)
    folds = {"all": [], "five_or_more": []}
    for game, (scores, groups) in zip(games, tables, strict=True):
        records = {label: np.zeros(6) for label in folds}
        for visible, cards, y in game:
            v, c = min(visible, 9), min(cards, 3)
            wins, losses = (score_all[v, i] - scores[v, i] for i in (1, 0))
            p = (wins + 0.5) / (wins + losses + 1)
            w, l = (group_all[v, c, i] - groups[v, c, i] for i in (1, 0))
            q = (w + 16 * p) / (w + l + 16)
            costs = (
                1,
                y,
                (p - y) ** 2,
                (q - y) ** 2,
                -math.log(p if y else 1 - p),
                -math.log(q if y else 1 - q),
            )
            for label, entry in records.items():
                if label == "all" or visible >= 5:
                    entry += costs
        for label, entry in records.items():
            folds[label].append(entry)
    result = {}
    rng = np.random.default_rng(497023)
    samples = rng.integers(0, len(games), (10000, len(games)))
    for label, arrays in folds.items():
        rows = np.asarray(arrays)
        n, wins, b0, b1, l0, l1 = rows.sum(axis=0)
        bs = rows[samples].sum(axis=1)
        interval = np.quantile((bs[:, 3] - bs[:, 2]) / bs[:, 0], [0.025, 0.975])
        result[label] = {
            "starts": int(n),
            "observed_terminal_turns": int(wins),
            "brier_visible": b0 / n,
            "brier_with_cards": b1 / n,
            "difference_brier": (b1 - b0) / n,
            "paired_game_bootstrap_interval": interval.tolist(),
            "log_loss_visible": l0 / n,
            "log_loss_with_cards": l1 / n,
        }
    return result


def crossing_counts(rows, cutoff):
    cohorts = {"all_entrants": Counter(), "winners": Counter()}
    for row in rows:
        for seat, entry in row["first_crossings"][cutoff].items():
            action = entry["action"]
            category = (
                action
                if action in AWARDS
                else "building_with_existing_award"
                if entry["held_awards"]
                else "building_without_award"
            )
            cohorts["all_entrants"][category] += 1
            if seat == row["winner"]:
                cohorts["winners"][category] += 1
    return {k: {"seats": sum(v.values()), **dict(v)} for k, v in cohorts.items()}


def audit():
    raw = SOURCE.read_bytes()
    catalog, *games = map(json.loads, gzip.decompress(raw).splitlines())
    assert {r["id"] for r in games} == {r["id"] for r in catalog["games"]} and len(games) == 105
    rows, all_turns, example_rows = zip(*(trace(g) for g in games), strict=True)
    changes = {
        award: sum(
            1 for r in rows for e in r["awards"] if e["kind"] == award and e["from"] is not None
        )
        for award in AWARDS
    }
    stat = {
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "boards": len(rows),
        "score_changes": sum(r["public_score_changes"] for r in rows),
        "starts": sum(r["starts"] for r in rows),
        "seats_checked": len(rows) * 4,
        "awards_after_named_holder": changes,
        "first_to_seven_visible_won": sum(r["winner"] == r["reached_seven_first"] for r in rows),
        "winner_visible_before_turn": dict(Counter(r["winner_start_score"] for r in rows)),
        "winner_visible_at_finish": dict(Counter(r["winner_final_visible"] for r in rows)),
        "winner_residual_points": dict(Counter(r["winner_terminal_residual"] for r in rows)),
        "winner_ending_awards": dict(
            Counter("+".join(r["winner_ending_awards"]) or "none" for r in rows)
        ),
        "winning_turn_awards": dict(
            Counter("+".join(sorted(r["winning_turn_awards"])) or "none" for r in rows)
        ),
        "winning_turn_race_named_min_max": {
            key: [sum(r["winning_turn_race"][key][j] for r in rows) for j in range(3)]
            for key in rows[0]["winning_turn_race"]
        },
        "neutral_terminal_compatible_games": sum(r["neutral_terminal_compatible"] for r in rows),
        "neutral_terminal_compatible_winners_with_road": sum(
            r["winner_would_lose_road_in_neutral_terminal"] for r in rows
        ),
        "first_visible_score_crossing": {
            cutoff: crossing_counts(rows, cutoff) for cutoff in (5, 7)
        },
        "risk_benchmark": risk_benchmark(all_turns),
        "examples": [r for r in example_rows if r],
    }
    return {"summary": stat, "games": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("run", "verify"))
    report = audit()
    path = HERE / "summary.json"
    detail_path = HERE / "games.jsonl.gz"
    summary = json.dumps(report["summary"], indent=2, sort_keys=True, allow_nan=False) + "\n"
    detail = "".join(
        json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n" for r in report["games"]
    ).encode()
    if parser.parse_args().command == "run":
        path.write_text(summary)
        detail_path.write_bytes(gzip.compress(detail, mtime=0))
    else:
        assert summary == path.read_text()
        assert gzip.decompress(detail_path.read_bytes()) == detail
    print(json.dumps({k: v for k, v in report["summary"].items() if k != "examples"}, indent=2))
