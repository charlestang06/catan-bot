"""Fit on a disjoint development panel and score exact-site acquisition forecasts."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np


def expit(logits):
    return 1.0 / (1.0 + np.exp(-np.clip(logits, -700, 700)))


HERE = Path(__file__).resolve().parent
FEATURES = [
    "road_count",
    "economic_11",
    "economic_2",
    "own_points",
    "rival_points",
    "rival_distance",
    "other_sites",
    "settlements_left",
]


def load(panel):
    with gzip.open(HERE / f"{panel}.jsonl.gz", "rt") as stream:
        return [json.loads(line) for line in stream]


def write(name, payload):
    (HERE / name).write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")


def arrays(games):
    pairs = [(game["board"], site) for game in games for site in game["sites"]]
    return (
        np.asarray([b for b, _ in pairs]),
        np.asarray([[s["features"][k] for k in FEATURES] for _, s in pairs], dtype=float),
        np.asarray([np.inf if s["own_turns"] is None else s["own_turns"] for _, s in pairs]),
    )


def ridge(z, y):
    beta = np.zeros(z.shape[1])
    penalty = np.diag([0] + [4.0] * (len(beta) - 1))
    for _ in range(100):
        prob = expit(z @ beta)
        gradient = z.T @ (prob - y) + penalty @ beta
        if np.max(np.abs(gradient)) < 1e-8:
            break
        hessian = z.T @ ((prob * (1 - prob))[:, None] * z) + penalty
        beta -= np.linalg.solve(hessian, gradient)
    else:
        raise RuntimeError("Ridge logistic fit did not converge")
    return beta.tolist()


def fit(games):
    _, x, turns = arrays(games)
    mean, sd = x.mean(axis=0), x.std(axis=0)
    sd = np.where(sd > 1e-9, sd, 1.0)
    z = np.column_stack([np.ones(len(x)), (x - mean) / sd])
    model = {
        "features": FEATURES,
        "mean": mean.tolist(),
        "sd": sd.tolist(),
        "development_boards": [g["board"] for g in games],
        "sites": len(x),
        "horizons": {},
    }
    for horizon in (2, 11):
        y = turns <= horizon

        model["horizons"][str(horizon)] = {
            "constant": float(y.mean()),
            "coefficients": ridge(z, y),
            "economic_coefficients": ridge(z[:, [0, 1 + FEATURES.index(f"economic_{horizon}")]], y),
        }
    return model


def estimate(features, model, horizon=11):
    """Forecast acquisition given the eight *pre-road* public_features from collect.py."""
    beta = np.asarray(model["horizons"][str(horizon)]["coefficients"])
    values = np.asarray([features[k] for k in model["features"]])
    return float(expit(beta[0] + ((values - model["mean"]) / model["sd"]) @ beta[1:]))


def counts(games):
    sites = [s for g in games for s in g["sites"]]
    return {
        "boards": len(games),
        "boards_with_sites": sum(bool(g["sites"]) for g in games),
        "sites": len(sites),
        "outcomes": dict(Counter(s["outcome"] for s in sites)),
        "acquired_own_turns": dict(
            sorted(Counter(s["own_turns"] for s in sites if s["own_turns"] is not None).items())
        ),
        "rival_distance": dict(
            sorted(Counter(s["features"]["rival_distance"] for s in sites).items())
        ),
        "route_lengths": dict(sorted(Counter(len(s["route"]) for s in sites).items())),
        "missing_hand_support": sum(not s["has_clocks"] for s in sites),
    }


def validate(games, model):
    board, x, turns = arrays(games)
    ids = [g["board"] for g in games]
    assert set(ids).isdisjoint(model["development_boards"])
    rng = np.random.default_rng(829471)
    draw = rng.integers(0, len(ids), (10000, len(ids)))
    result = counts(games)
    forecasts = {}
    for h in (2, 11):
        y = turns <= h
        hs = model["horizons"][str(h)]
        rates = {
            "constant": np.full(len(x), hs["constant"]),
            "economic": x[:, FEATURES.index(f"economic_{h}")],
            "fitted": np.asarray(
                [estimate(s["features"], model, h) for g in games for s in g["sites"]]
            ),
        }
        j = FEATURES.index(f"economic_{h}")
        intercept, slope = hs["economic_coefficients"]
        rates["economic_recalibrated"] = expit(
            intercept + slope * (x[:, j] - model["mean"][j]) / model["sd"][j]
        )
        metrics = {}
        for key, p in rates.items():
            clip = np.clip(p, 0.01, 0.99)
            metrics[key] = {
                "mean_p": float(p.mean()),
                "observed": float(y.mean()),
                "brier": float(((p - y) ** 2).mean()),
                "log_loss": float(
                    (-y.astype(float) * np.log(clip) - (1 - y) * np.log1p(-clip)).mean()
                ),
            }
        improvement = {}
        for other in ("constant", "economic", "economic_recalibrated"):
            diff = (rates[other] - y) ** 2 - (rates["fitted"] - y) ** 2
            sum_by_board = np.asarray([diff[board == b].sum() for b in ids])
            count_by_board = np.asarray([(board == b).sum() for b in ids])
            boot = sum_by_board[draw].sum(axis=1) / count_by_board[draw].sum(axis=1)
            improvement[other] = [float(diff.mean()), *np.quantile(boot, [0.025, 0.975]).tolist()]
        strata = {}
        for name, mask in {
            "rival_connected": x[:, 5] == 0,
            "rival_one_road": x[:, 5] == 1,
            "rival_more_distant": x[:, 5] > 1,
            "own_7plus": x[:, 3] >= 7,
            "own_before_7": x[:, 3] < 7,
        }.items():
            if mask.any():
                strata[name] = {
                    "sites": int(mask.sum()),
                    "observed": float(y[mask].mean()),
                    **{k: float(v[mask].mean()) for k, v in rates.items()},
                }
        forecasts[str(h)] = {"metrics": metrics, "brier_improvement": improvement, "strata": strata}
    result["forecasts"] = forecasts
    return result


def main():
    choice = argparse.ArgumentParser()
    choice.add_argument("phase", choices=["fit", "score"])
    phase = choice.parse_args().phase
    dev = load("development")
    assert [g["board"] for g in dev] == list(range(932417000, 932417096))
    if phase == "fit":
        write("model.json", fit(dev))
        write("development-summary.json", counts(dev))
    else:
        heldout = load("heldout")
        assert [g["board"] for g in heldout] == list(range(932418000, 932418096))
        model = json.loads((HERE / "model.json").read_text())
        assert model == fit(dev)
        result = validate(heldout, model)
        result["model_sha256"] = hashlib.sha256((HERE / "model.json").read_bytes()).hexdigest()
        write("heldout-summary.json", result)


if __name__ == "__main__":
    main()
