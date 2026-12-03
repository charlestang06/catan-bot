"""Evaluate championship turn-start probabilities on stock v8 end turns."""

import argparse
import gzip
import hashlib
import json
import math
import runpy
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from colonist_rl.planner.robber_policy import _threat

HERE = Path(__file__).resolve().parent


def fit_human():
    audit = runpy.run_path(str(HERE / "championship/audit.py"))
    catalog, *games = map(json.loads, gzip.decompress(audit["SOURCE"].read_bytes()).splitlines())
    assert len(games) == len(catalog["games"]) == 105
    scores, counts = Counter(), Counter()
    for game in games:
        _, turns, _ = audit["trace"](game)
        for vp, dev, win in turns:
            scores[min(vp, 9), win] += 1
            counts[min(vp, 9), min(dev, 3), win] += 1
    assert sum(scores.values()) == 6977

    def predict(vp, dev):
        score, cards = min(vp, 9), min(dev, 3)
        p = (scores[score, 1] + 0.5) / (scores[score, 0] + scores[score, 1] + 1)
        q = (counts[score, cards, 1] + 16 * p) / (
            counts[score, cards, 0] + counts[score, cards, 1] + 16
        )
        return p, q

    return predict


def credit(values, winner):
    highest = max(values.values())
    return int(values[winner] == highest) / sum(v == highest for v in values.values())


def evaluate(rows, predict, min_score):
    rankings = np.zeros(4)
    # Per-board sufficient statistics preserve within-board dependence in resampling.
    boards = []
    for row in rows:
        board = np.zeros(6)
        for i, end in enumerate(row["ends"]):
            rivals = {s: p for s, p in enumerate(end["players"]) if s != row["seat"]}
            if max(p["vp"] for p in rivals.values()) < min_score:
                continue
            by_score, with_cards = {}, {}
            for seat, player in rivals.items():
                by_score[seat], with_cards[seat] = predict(player["vp"], player["dev"])
            win = int(i == len(row["ends"]) - 1 and row["winner"] != row["seat"])
            p, q = (
                1 - math.prod(1 - v for v in model.values()) for model in (by_score, with_cards)
            )
            board += [1, win, p, q, (win - p) ** 2, (win - q) ** 2]
            if win:
                stock_threat = {
                    s: _threat(SimpleNamespace(victory_points=r["vp"], development_count=r["dev"]))
                    for s, r in rivals.items()
                }
                for j, model in enumerate(
                    ({s: r["vp"] for s, r in rivals.items()}, by_score, with_cards, stock_threat)
                ):
                    rankings[j] += credit(model, row["winner"])
        boards.append(board)
    n, wins, p, q, bp, bq = np.sum(boards, axis=0)
    rng = np.random.default_rng(810641)
    sums = np.zeros((20000, 6))
    for field in sorted({r["field"] for r in rows}):
        for seat in range(4):
            group = np.array(
                [
                    b
                    for b, r in zip(boards, rows, strict=True)
                    if r["field"] == field and r["seat"] == seat
                ]
            )
            sums += group[rng.integers(len(group), size=(len(sums), len(group)))].sum(axis=1)
    return {
        "starts": int(n),
        "rival_wins": int(wins),
        "observed": wins / n,
        "mean_risk_score": p / n,
        "mean_risk_with_dev": q / n,
        "brier_score": bp / n,
        "brier_with_dev": bq / n,
        "brier_difference": (bq - bp) / n,
        "paired_board_ci95": np.quantile(
            (sums[:, 5] - sums[:, 4]) / sums[:, 0], [0.025, 0.975]
        ).tolist(),
        "first_place_fractional_credit": dict(
            zip(
                ("visible_leader", "score", "with_dev", "stock_robber_threat"),
                rankings.tolist(),
                strict=True,
            )
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["run", "check"])
    mode = parser.parse_args().phase
    raw = gzip.decompress((HERE / "agent/turns.jsonl.gz").read_bytes())
    assert (
        hashlib.sha256(raw).hexdigest()
        == json.loads((HERE / "agent/summary.json").read_bytes())["journal_sha256"]
    )
    rows = [json.loads(line) for line in raw.splitlines()]
    predict = fit_human()
    result = {
        k: evaluate(rows, predict, cutoff) for k, cutoff in (("all", 0), ("rival_at_seven", 7))
    }
    assert (result["all"]["starts"], result["all"]["rival_wins"]) == (1034, 41)
    path = HERE / "transfer-results.json"
    if mode == "run":
        path.write_text(json.dumps(result, indent=2) + "\n")
    else:
        assert result == json.loads(path.read_bytes())
    print(json.dumps(result))


if __name__ == "__main__":
    main()
