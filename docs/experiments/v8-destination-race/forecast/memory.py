"""Measure incremental information in the acting seat's live destination memory."""

import argparse
import json
from collections import Counter

import numpy as np
from capture import HERE
from predictions import records
from score import CELL_STRENGTH, SMOOTH, cell, diff_summary, fit, stratified_weights


def memory_cell(row):
    return (cell(row), row["source"] == "remembered")


def experiment(development, heldout, slots):
    simple = fit(development)
    parent = {k: np.array(d["p"]) for k, d in simple["cells"].items()}
    child = {}
    for k in {memory_cell(r) for r in development}:
        selected = [r for r in development if memory_cell(r) == k]
        count = np.bincount([r["truth"] for r in selected], minlength=9)
        child[k] = (count + CELL_STRENGTH * parent[k[0]]) / (len(selected) + CELL_STRENGTH)
    y = np.array([r["truth"] for r in heldout])
    preds = [[], []]
    for r in heldout:
        original = parent.get(cell(r), np.array(simple["global"]))
        preds[0].append(original)
        preds[1].append(child.get(memory_cell(r), original))
    scores = []
    for probs in map(np.array, preds):
        smoothed = (1 - SMOOTH) * probs + SMOOTH / 9
        scores.append(
            {
                "brier9": np.square(np.eye(9)[y] - smoothed).sum(axis=1),
                "logloss9": -np.log(smoothed[np.arange(len(y)), y]),
                "brier_own_exact": np.square(probs[:, 0] - (y == 0)),
                "brier_rival": np.square(
                    probs[:, [1, 2, 3, 5, 6, 7]].sum(axis=1) - np.isin(y, [1, 2, 3, 5, 6, 7])
                ),
            }
        )
    weights = stratified_weights(heldout, slots)
    metrics = {
        name: {
            "geometry": float(scores[0][name].mean()),
            "geometry_and_memory": float(scores[1][name].mean()),
            **diff_summary(scores[1][name] - scores[0][name], weights),
        }
        for name in scores[0]
    }
    slices = {}
    for name, rows in (("development", development), ("holdout", heldout)):
        slices[name] = {}
        for flag in (True, False):
            subset = [r for r in rows if (r["source"] == "remembered") == flag]
            slices[name]["remembered" if flag else "other"] = {
                "projects": len(subset),
                "boards": len({r["board"] for r in subset}),
                "own_exact": sum(r["truth"] == 0 for r in subset),
                "rival_first": sum(r["truth"] in [1, 2, 3, 5, 6, 7] for r in subset),
                "road_distances": dict(Counter(r["roads"] for r in subset)),
            }
    return {"metrics": metrics, "strata": slices}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    slots = json.loads((HERE / "assignments.json").read_bytes())["schedules"]["holdout"]
    data = experiment(
        records(HERE / "development-predictions.jsonl.gz"),
        records(HERE / "holdout-predictions.jsonl.gz"),
        slots,
    )
    raw = json.dumps(data, indent=2, sort_keys=True) + "\n"
    out = HERE / "memory.json"
    if a.mode == "run":
        out.write_text(raw)
    assert out.read_text() == raw
    print(data["metrics"], flush=True)


if __name__ == "__main__":
    main()
