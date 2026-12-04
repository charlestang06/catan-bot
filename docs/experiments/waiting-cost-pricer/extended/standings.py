"""Recount paired wins and standings directly from the two full-game journals."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from math import comb, isclose
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NAMES = ("win_pp", "capped_points", "finishing_place")


def read_journal(path, report):
    raw = gzip.decompress(path.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == json.loads(report.read_bytes())["journal_sha256"]
    return list(map(json.loads, raw.splitlines()))


def score(game, seat):
    winner, points = game["winner"], game["points"]
    assert points[winner] >= 10
    if seat == winner:
        place = 1
    else:
        opponents = [p for i, p in enumerate(points) if i not in (winner, seat)]
        place = (
            2
            + sum(p > points[seat] for p in opponents)
            + sum(p == points[seat] for p in opponents) / 2
        )
    return [100 * int(winner == seat), min(points[seat], 10), place]


def face_breakdown(quotes):
    leaders, threshold_dependent = Counter(), Counter()
    calls = [p for p in quotes if p is not None and p["buy_card"]]
    for p in calls:
        amounts = {
            face: p["draw_probabilities"][face] * (value - p["settle_value"])
            for face, value in p["card_type_values"].items()
        }
        assert isclose(sum(amounts.values()), p["margin"], abs_tol=1e-10)
        for face, amount in amounts.items():
            if isclose(amount, max(amounts.values()), abs_tol=1e-12):
                leaders[face] += 1
            if p["margin"] - amount <= 1 / 32:
                threshold_dependent[face] += 1
    return {
        "buy_calls": len(calls),
        "largest_contribution_including_ties": dict(leaders),
        "calls_requiring_face_premium": dict(threshold_dependent),
    }


def describe(panels, comparator):
    cells = defaultdict(list)
    differences = []
    base_scores, priced_scores = [], []
    overrides = 0
    for name, rows in panels:
        for r in rows:
            a = np.asarray(score(r[comparator], r["seat"]))
            b = np.asarray(score(r["priced"], r["seat"]))
            base_scores.append(a)
            priced_scores.append(b)
            delta = b - a
            cells[(name, r["field"], r["seat"])].append(delta)
            differences.append(delta)
            quote = r["decisions"]["priced"]
            is_override = bool(quote and quote["selected"]["kind"] == "BUY_DEVELOPMENT_CARD")
            overrides += is_override
            if not is_override:
                assert r["priced"] == r["stock"]
    n = len(differences)
    deltas = np.array(differences)
    rng = np.random.default_rng(997784903)
    samples = np.zeros((20000, len(NAMES)))
    for _, cell in sorted(cells.items()):
        values = np.array(cell)
        sampled = rng.integers(len(values), size=(len(samples), len(values)))
        samples += values[sampled].sum(axis=1) / n
    lo, hi = np.quantile(samples, [0.025, 0.975], axis=0)
    gained = int((deltas[:, 0] > 0).sum())
    lost = int((deltas[:, 0] < 0).sum())
    discordant = gained + lost
    exact = min(
        1.0, 2 * sum(comb(discordant, i) for i in range(min(gained, lost) + 1)) / 2**discordant
    )
    return {
        "boards": n,
        "card_overrides": overrides,
        "wins_gained": gained,
        "wins_lost": lost,
        "exact_paired_p": exact,
        "metrics": {
            key: {
                "priced": float(b),
                "comparator": float(a),
                "difference": float(d),
                "ci95": [float(l), float(h)],
            }
            for key, b, a, d, l, h in zip(
                NAMES,
                np.mean(priced_scores, axis=0),
                np.mean(base_scores, axis=0),
                deltas.mean(axis=0),
                lo,
                hi,
                strict=True,
            )
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    prior = read_journal(
        HERE.parent / "arena/screen-games.jsonl.gz", HERE.parent / "arena/screen-summary.json"
    )
    new = read_journal(HERE / "games/games.jsonl.gz", HERE / "games/summary.json")
    assert (
        len(prior) == 128 and len(new) == 384 and len({r["layout"] for r in (*prior, *new)}) == 512
    )
    pool = [("screen", prior), ("extension", new)]
    result = {
        stage: {baseline: describe(panels, baseline) for baseline in ("stock", "safety")}
        for stage, panels in (("fresh", pool[1:]), ("pooled", pool))
    }
    reported = json.loads((HERE / "games/summary.json").read_bytes())["panels"]["all"]["paired"]
    for arm in ("stock", "safety"):
        measured = result["fresh"][arm]
        expected = reported["priced_minus_" + arm]
        assert np.isclose(measured["metrics"]["win_pp"]["difference"], expected["delta_pp"])
        assert np.allclose(measured["metrics"]["win_pp"]["ci95"], expected["ci95_pp"])
        assert np.isclose(measured["exact_paired_p"], expected["exact_paired_p_two_sided"])
    sample = HERE / "positions/screen.jsonl.gz"
    with gzip.open(sample, "rt") as stream:
        positions = list(map(json.loads, stream))
    assert len(positions) == 384 and len({r["layout"] for r in (*positions, *new)}) == 768
    result["fresh_face_contributions"] = {
        "whole_games": face_breakdown(
            r["decisions"]["priced"]["price"] for r in new if r["decisions"]["priced"]
        ),
        "position_screen": face_breakdown(r.get("price") for r in positions),
    }
    path = HERE / "standings.json"
    if args.verify:
        assert result == json.loads(path.read_bytes())
    else:
        path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
