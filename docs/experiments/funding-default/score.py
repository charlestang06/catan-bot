"""Recompute the tournament results from the four-seat terminal score journal."""

import gzip
import hashlib
import json
from itertools import product
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
METRICS = ("vp", "first", "mean_place", "vp_share", "second", "third", "fourth")
ARMS = ("control", "candidate")
TABLES = ("hybrid", "peer")
BOARDS = range(735396000, 735396096)


def score(arm, seat):
    raw, winner = arm["scores"], arm["winner"]
    if len(raw) != 4 or winner not in range(4) or raw[winner] < 10 or arm["vp"] != raw[seat]:
        raise ValueError("Invalid terminal VP or winner")
    vp = [min(value, 10) for value in raw]
    if seat == winner:
        rank, credits = 1, [0.0] * 3
    else:
        losers = [value for i, value in enumerate(vp) if i != winner]
        first_place = 2 + sum(value > vp[seat] for value in losers)
        tied = losers.count(vp[seat])
        places = range(first_place, first_place + tied)
        rank = (places[0] + places[-1]) / 2
        credits = [1 / tied if place in places else 0.0 for place in (2, 3, 4)]
    return [vp[seat], seat == winner, rank, vp[seat] / sum(vp), *credits]


def check_group(values, mask, draws, expected, title):
    board_counts = mask.sum(axis=1)
    count = int(board_counts.sum())
    if count != expected["pairs"]:
        raise ValueError(f"Wrong number of paired games for {title}")
    # Each bootstrap draw keeps both policies, all seats and both opponents on a board together.
    per_board = (values * mask[:, :, None, None]).sum(axis=1)
    means = per_board.sum(axis=0) / count
    delta = means[1] - means[0]
    sampled = (draws @ (per_board[:, 1] - per_board[:, 0])) / (draws @ board_counts)[:, None]
    lower, upper = np.quantile(sampled, [0.025, 0.975], axis=0)
    print(f"\n{title} ({count} pairs)")
    print(
        f"{'metric':<12} {'v5':>9} {'funding':>9} {'difference':>12} {'lower 95%':>12} {'upper 95%':>12}"
    )
    for metric, result in zip(METRICS, np.array([*means, delta, lower, upper]).T, strict=True):
        np.testing.assert_allclose(result, expected["results"][metric], rtol=0, atol=1e-12)
        print(
            f"{metric:<12} {result[0]:9.5f} {result[1]:9.5f} {result[2]:12.5f} {result[3]:12.5f} {result[4]:12.5f}"
        )


def main():
    archive = json.loads((HERE / "archived-results.json").read_bytes())
    journal = HERE / "scores.jsonl.gz"
    if hashlib.sha256(journal.read_bytes()).hexdigest() != archive["source_sha256"]:
        raise ValueError("Score journal checksum differs from the original study")
    with gzip.open(journal, "rt") as stream:
        rows = [json.loads(line) for line in stream]
    keys = [(r["board"], r["seat"], r["table"]) for r in rows]
    if keys != list(product(BOARDS, range(4), TABLES)):
        raise ValueError("Incomplete or misordered board, seat and table assignments")
    values = np.array([[score(r[a], r["seat"]) for a in ARMS] for r in rows])
    values = values.reshape(len(BOARDS), 8, 2, len(METRICS))
    first = values[:, :, :, METRICS.index("first")]
    both_lost = (first == 0).all(axis=2)
    bootstrap = archive["bootstrap"]
    rng = np.random.default_rng(bootstrap["seed"])
    draws = rng.multinomial(len(BOARDS), np.full(len(BOARDS), 1 / len(BOARDS)), bootstrap["draws"])
    check_group(values, np.ones_like(both_lost), draws, archive["all"], "All assignments")
    check_group(values, both_lost, draws, archive["both_lost"], "Neither policy won")
    places = values[both_lost, :, METRICS.index("mean_place")]
    change = places[:, 1] - places[:, 0]
    outcomes = {
        "improved": int((change < 0).sum()),
        "equal": int((change == 0).sum()),
        "worsened": int((change > 0).sum()),
    }
    if outcomes != archive["both_lost_rank_change"]:
        raise ValueError("Matched losing places disagree with the archive")
    for i, table in enumerate(TABLES):
        wins = first[:, i :: len(TABLES)].sum(axis=(0, 1)).astype(int).tolist()
        if wins != archive["wins_by_table"][table]:
            raise ValueError(f"Win totals disagree on the {table} table")
    print(
        "\nJournal checksum, both sets of means and intervals, losing places, and table wins verified."
    )


if __name__ == "__main__":
    main()
