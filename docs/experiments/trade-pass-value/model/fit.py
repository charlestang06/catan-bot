"""Fit paired terminal win changes with a fixed weighted ridge model; split diagnostics by board."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from pass_model import FEATURES, predict, veto

HERE = Path(__file__).resolve().parent
RIDGE = 0.5


def flatten(rows):
    roots = []
    for row in rows:
        for root in row["roots"]:
            actor = row["seat"]
            recipient = root["offer"]["recipient"]
            targets = [[int(t["send"]["winner"] == p) - int(t["pass"]["winner"] == p) for p in (actor, recipient)]
                       for t in root["tapes"]]
            roots.append({"board": row["board"], "turn": root["turn"], "weight": root["sampling_weight"],
                          "target": np.mean(targets, axis=0), "features": root["features"],
                          "accepted": root["tapes"][0]["send"]["accepted"], "stratum": root["stratum"]})
    return roots


def fit(rows):
    x = np.array([r["features"] for r in rows])
    y = np.array([r["target"] for r in rows])
    w = np.array([r["weight"] for r in rows], dtype=float)
    w /= w.sum()
    center = w @ x
    scale = np.sqrt(w @ (x - center) ** 2)
    scale[scale < 1e-10] = 1
    z = (x - center) / scale
    intercept = w @ y
    lhs = z.T @ (w[:, None] * z) + RIDGE * np.eye(x.shape[1])
    rhs = z.T @ (w[:, None] * (y - intercept))
    coefs = np.linalg.solve(lhs, rhs)
    return {"features": list(FEATURES), "targets": ["focal", "recipient"], "ridge": RIDGE,
            "intercepts": intercept.tolist(), "slopes": coefs.tolist(), "scale": scale.tolist(),
            "center": center.tolist()}


def diagnostics(rows, predicted, baseline):
    weights = np.array([r["weight"] for r in rows])
    y = np.array([r["target"] for r in rows])
    predicted, baseline = np.asarray(predicted), np.asarray(baseline)
    decisions = np.array([veto(d) for d in predicted])
    result = {"weighted_rmse": np.sqrt(np.average((y - predicted) ** 2, weights=weights, axis=0)).tolist(),
              "constant_rmse": np.sqrt(np.average((y - baseline) ** 2, weights=weights, axis=0)).tolist()}
    for name, mask in (("all", np.ones(len(rows), dtype=bool)), ("would_pass", decisions), ("would_send", ~decisions)):
        count = int(mask.sum())
        result[name] = {"roots": count, "weighted_opportunities": int(weights[mask].sum())}
        if count:
            result[name].update(mean_observed=np.average(y[mask], weights=weights[mask], axis=0).tolist(),
                                mean_predicted=np.average(predicted[mask], weights=weights[mask], axis=0).tolist())
    return result


def write(name, result):
    (HERE / name).write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


def main():
    data = HERE / "development.jsonl.gz"
    with gzip.open(data, "rt") as stream:
        boards = list(map(json.loads, stream))
    book = json.loads((HERE / "boards.json").read_text())
    assert [b["job"] for b in boards] == book["jobs"]
    roots = flatten(boards)
    w = [r["weight"] for r in roots]
    assert sum(w) == sum(sum(r["eligible_counts"].values()) for r in boards)
    for b in boards:
        for r in b["roots"]:
            assert r["sampling_weight"] == b["eligible_counts"][r["stratum"]]
            assert [t["seed"] for t in r["tapes"]] == b["job"]["future_tapes"]
            assert all(t["send"]["winner"] in range(4) and t["pass"]["winner"] in range(4) for t in r["tapes"])
    first = book["jobs"][0]["board"]
    folds = [((r["board"] - first) // 2) % 6 for r in roots]
    estimates = np.zeros((len(roots), 2))
    constant = np.zeros_like(estimates)
    for fold in sorted(set(folds)):
        models = fit([r for r, group in zip(roots, folds, strict=True) if group != fold])
        for i, (r, group) in enumerate(zip(roots, folds, strict=True)):
            if group == fold:
                estimates[i] = predict(r["features"], models)
                constant[i] = models["intercepts"]
    model = fit(roots)
    model["development_sha256"] = hashlib.sha256(data.read_bytes()).hexdigest()
    model["development_board_count"] = len(boards)
    model["development_root_count"] = len(roots)
    write("coefficients.json", model)
    t = [tape for b in boards for r in b["roots"] for tape in r["tapes"]]
    refused = [pair for pair in t if not pair["send"]["accepted"]]
    result = {"boards": len(boards), "boards_with_roots": sum(bool(b["roots"]) for b in boards),
              "roots": len(roots), "covered_opportunities": sum(w), "root_pairs": len(t),
              "total_terminal_continuations": len(t) * 2, "common_roll_checks": sum(p["common_rolls"] for p in t),
              "refused_pairs": len(refused),
              "refused_different_winner": sum(p["send"]["winner"] != p["pass"]["winner"] for p in refused),
              "strata": {s: {"roots": sum(r["stratum"] == s for r in roots),
                             "opportunities": sum(r["weight"] for r in roots if r["stratum"] == s)}
                         for s in ("agree", "disagree")},
              "six_fold_out_of_board": diagnostics(roots, estimates, constant),
              "training_fit": diagnostics(roots, [predict(r["features"], model) for r in roots],
                                          [model["intercepts"]] * len(roots))}
    write("development-results.json", result)
    print(f"Fitted {len(roots)} eligible roots, {len(t)} matched pairs on {len(boards)} boards.", flush=True)


if __name__ == "__main__":
    main()
