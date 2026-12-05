"""Summarize reciprocal lone-seat matches with board-clustered uncertainty."""

import argparse
import itertools
import json
import random
import statistics
from collections import Counter
from pathlib import Path


def summarize(manifest, rows):
    keys = [(seed, lineup) for seed in manifest["boards"] for lineup in manifest["lineups"]]
    indexed = {(row["seed"], row["lineup"]): row for row in rows}
    if len(indexed) != len(rows) or indexed.keys() - set(keys):
        raise ValueError("Game records contain duplicates or assignments outside the manifest")
    labels = tuple(sorted(set("".join(manifest["lineups"]))))
    opponent, v10 = labels
    if v10 != "V" or len(manifest["lineups"]) != 8:
        raise ValueError("Expected four rotations in each of two reciprocal fields")

    fields = {}
    for lone in ("V", opponent):
        games = [indexed[key] for key in keys if key in indexed and key[1].count(lone) == 1]
        resolved = [row for row in games if row["winner"] is not None]
        wins = Counter(row["lineup"][row["winner"]] for row in resolved)
        fields[lone] = {"expected": len(manifest["boards"]) * 4, "resolved": len(resolved),
                        "lone_wins": wins[lone], "wins": dict(wins),
                        "seat_games": {bot: len(resolved) * (1 if bot == lone else 3) for bot in labels}}

    complete = []
    seat_pairs = Counter()
    unresolved = []
    for seed in manifest["boards"]:
        board = [indexed.get((seed, lineup)) for lineup in manifest["lineups"]]
        board_keys = [(seed, lineup) for lineup in manifest["lineups"]]
        unresolved.extend(
            {"seed": seed, "lineup": lineup, "recorded": row is not None}
            for (_, lineup), row in zip(board_keys, board, strict=True)
            if row is None or row["winner"] is None
        )
        board_hashes = {row["board_sha256"] for row in board if row and "board_sha256" in row}
        if len(board_hashes) > 1:
            raise ValueError(f"Board hashes disagree for seed {seed}")
        if any(row is None or row["winner"] is None for row in board):
            continue
        by_lone = {
            (lone, lineup.index(lone)): indexed[(seed, lineup)]["winner"] == lineup.index(lone)
            for lineup in manifest["lineups"] for lone in labels if lineup.count(lone) == 1
        }
        wins_v = sum(by_lone[("V", seat)] for seat in range(4))
        wins_o = sum(by_lone[(opponent, seat)] for seat in range(4))
        complete.append({"seed": seed, "v10_lone_wins": wins_v, "opponent_lone_wins": wins_o,
                         "difference": (wins_v - wins_o) / 4})
        for seat in range(4):
            a, b = by_lone[("V", seat)], by_lone[(opponent, seat)]
            seat_pairs[{(True, True): "both_lone_win", (False, False): "neither_lone_wins",
                        (True, False): "v10_only", (False, True): "opponent_only"}[(a, b)]] += 1
    differences = [row["difference"] for row in complete]
    summary = {"fields": fields, "unresolved": unresolved, "boards": complete,
               "seat_pairs": dict(seat_pairs), "paired": paired_interval(differences)}
    summary["activity"] = [activity(rows, labels, lone) for lone in ("V", opponent)]
    return summary


def paired_interval(differences):
    size = len(differences)
    if size == 0:
        return None
    signed = sum(differences)
    extreme = sum(abs(sum(s * d for s, d in zip(signs, differences))) >= abs(signed)
                  for signs in itertools.product((-1, 1), repeat=size))
    rng = random.Random(917406)
    boots = sorted(statistics.mean(rng.choices(differences, k=size)) for _ in range(50_000))
    return {"mean_lone_rate_difference": signed / size,
            "percentile_interval_95": [boots[1249], boots[48749]] if size > 1 else None,
            "exact_sign_flip_p": extreme / 2**size}


def activity(rows, labels, lone):
    result = {"lone": lone}
    for bot in labels:
        seats = [
            (row["latency"][seat], row["trading"][seat]) for row in rows
            if row["winner"] is not None and row["lineup"].count(lone) == 1
            for seat, label in enumerate(row["lineup"]) if label == bot
        ]
        counts = Counter()
        for _, trading in seats:
            counts.update(trading)
        calls = sum(latency["count"] for latency, _ in seats)
        total_us = sum(latency["sum_us"] for latency, _ in seats)
        maxima = [latency["max_us"] for latency, _ in seats if latency["count"]]
        p95s = [latency["p95_us"] for latency, _ in seats if latency["count"]]
        result[bot] = {"seat_games": len(seats), "trading": dict(counts), "timed_calls": calls,
                       "mean_ms": total_us / (1000 * calls) if calls else None,
                       "max_ms": max(maxima) / 1000 if maxima else None,
                       "median_seat_game_p95_ms": statistics.median(p95s) / 1000 if p95s else None}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("games", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    games = [json.loads(line) for line in args.games.read_text().splitlines()]
    args.output.write_text(json.dumps(summarize(manifest, games), indent=2) + "\n")


if __name__ == "__main__":
    main()
