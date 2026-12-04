"""Predict Army acquisition after a second Knight, holding out each championship game."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODELS = ("base_rate", "time_and_cards", "time_cards_and_rivals")


def observations(game):
    for row in game["seconds"]:
        timing = (min((row["turn"] - 1) // 16, 4), min(row["other_cards_held"], 2))
        rivals = (
            "incumbent" if row["incumbent"] else "tied" if row["rival_knights"] >= 2 else "ahead"
        )
        keys = ("all", timing, (*timing, rivals))
        claim = row["claim_in_own_turns"]
        yield keys, int(claim is not None and claim <= 4)


def score(games):
    obs = [list(observations(g)) for g in games]
    forecasts = []
    game_losses = []
    for test, game in enumerate(games):
        counts = Counter()
        for train, rows in enumerate(obs):
            if train != test:
                for keys, y in rows:
                    counts.update((key, y) for key in keys)
        scores = []
        for keys, outcome in obs[test]:
            probability = 0.5
            predictions = []
            for i, key in enumerate(keys):
                prior_strength = 1 if i == 0 else 8
                probability = (counts[key, 1] + prior_strength * probability) / (
                    counts[key, 1] + counts[key, 0] + prior_strength
                )
                predictions.append(probability)
            y = float(outcome)
            p = np.array(predictions)
            scores.append(((p - y) ** 2, -(y * np.log(p) + (1 - y) * np.log1p(-p))))
            forecasts.append({"game": game["game"], "outcome": outcome, "predicted": predictions})
        totals = np.array(scores).sum(axis=0) if scores else np.zeros((2, len(MODELS)))
        game_losses.append([*totals[0], *totals[1], len(scores)])
    totals = np.array(game_losses)
    full = totals.sum(axis=0)
    rng = np.random.default_rng(998616202)
    samples = totals[rng.integers(len(games), size=(20000, len(games)))].sum(axis=1)
    metrics = {}
    for metric, offset in (("brier", 0), ("log_loss", len(MODELS))):
        values = full[offset : offset + len(MODELS)] / full[-1]
        d = samples[:, offset + 2] - samples[:, offset + 1]
        metrics[metric] = {
            "mean": dict(zip(MODELS, map(float, values), strict=True)),
            "with_rivals_minus_without": float(values[2] - values[1]),
            "game_ci95": np.quantile(d / samples[:, -1], [0.025, 0.975]).tolist(),
        }
    return {
        "positions": len(forecasts),
        "games": len(games),
        "positives": sum(r["outcome"] for r in forecasts),
        "comparison": metrics,
        "predictions": forecasts,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("run", "verify"))
    phase = cli.parse_args().phase
    with gzip.open(HERE / "games.jsonl.gz", "rt") as reader:
        games = list(map(json.loads, reader))
    out = score(games)
    assert out["games"] == 105 and out["positions"] == 220 and out["positives"] == 87
    path = HERE / "forecast.json"
    if phase == "run":
        path.write_text(json.dumps(out, indent=2) + "\n")
    else:
        assert json.loads(path.read_bytes()) == out
    print(out["comparison"])


if __name__ == "__main__":
    main()
