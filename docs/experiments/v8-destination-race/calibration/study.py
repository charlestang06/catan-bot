"""Fit only on development boards and evaluate the fixed correction on simulator and human play."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from model import FEATURES, distribution, features

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = HERE.parents[3]


def rows(stage):
    path = EXP / "forecast" / (stage + ".jsonl.gz")
    result = []
    for b in map(json.loads, gzip.decompress(path.read_bytes()).splitlines()):
        for pr in b["projects"]:
            view = view_from_dict(
                {
                    "format": "colonist-rl.observation",
                    "version": 1,
                    "observation": dict(pr["view"], board=b["public_board"]),
                }
            )
            p, x = features(view, pr["site"])
            first = pr["first"]
            label = (
                (first["seat"] + 4 * int(first["site"] != pr["site"]))
                if first and first["offset"] < 8
                else 8
            )
            result.append((b["board"], view.player_id, label, p, x))
    return result


def human_rows():
    cases = [
        r
        for r in map(
            json.loads,
            gzip.decompress((EXP / "humans/decisions.jsonl.gz").read_bytes()).splitlines(),
        )
        if r["split"] == "holdout" and r["complete"]
    ]
    with gzip.open(ROOT / "datasets/stac-decisions-v1/holdout/decisions.jsonl.gz", "rt") as f:
        lookup = {
            r["id"]: r["observation"]
            for r in map(json.loads, f)
            if r["id"] in {c["root"] for c in cases}
        }
    result = {}
    for r in cases:
        p, x = features(view_from_dict(lookup[r["root"]]), r["site"])
        relative = r["observed"]
        label = 8 if relative == 8 else (r["seat"] + relative % 4) % 4 + 4 * (relative >= 4)
        result.setdefault(r["cohort"], []).append((r["game"], r["seat"], label, p, x))
    return result


def fit(training):
    x = np.stack([r[4] for r in training])
    y = np.eye(9)[[r[2] for r in training]]
    center = np.zeros(len(FEATURES))
    center[0] = 1
    beta = center.copy()

    def objective(b):
        p = distribution(x, b)
        return float(-np.sum(y * np.log(np.maximum(p, 1e-16))) + 2 * np.square(b - center).sum())

    for _ in range(100):
        p = distribution(x, beta)
        mean = (x * p[:, :, None]).sum(axis=1, keepdims=True)
        centered = x - mean
        h = np.einsum("nat,nas,na->ts", centered, centered, p) + 4 * np.eye(len(beta))
        g = np.einsum("nat,na->t", x, p - y) + 4 * (beta - center)
        if abs(g).max() < 1e-7:
            break
        step = np.linalg.solve(h, g)
        for length in (1, 0.5, 0.25, 0.125, 0.0625, 0.03125, 0.015625):
            trial = beta - length * step
            if objective(trial) < objective(beta) + 1e-12:
                beta = trial
                break
        else:
            raise RuntimeError("Calibration line search did not converge")
    assert abs(g).max() < 1e-6
    return beta


def summarize(samples, beta):
    measured = {}
    methods = {}
    y = np.eye(9)[[r[2] for r in samples]]
    seats = np.array([r[1] for r in samples])
    rival = np.array([[i < 8 and i % 4 != seat for i in range(9)] for seat in seats])
    families = ("brier", "rival_brier", "log_loss", "own_exact_brier")
    board_ids = np.array([r[0] for r in samples])
    for key in ("structural", "calibrated"):
        probs = np.stack(
            [r[3] if key == "structural" else distribution(r[4], beta) for r in samples]
        )
        loss = np.column_stack(
            (
                np.square(y - probs).sum(axis=1),
                np.square(((y - probs) * rival).sum(axis=1)),
                -(y * np.log(np.maximum(probs, 1e-8))).sum(axis=1),
                np.square((y - probs)[np.arange(len(y)), seats]),
            )
        )
        measured[key] = dict(zip(families, loss.mean(axis=0).tolist(), strict=True))
        methods[key] = loss
    unique = sorted(set(board_ids))
    delta = methods["calibrated"] - methods["structural"]
    sums = np.stack([delta[board_ids == q].sum(axis=0) for q in unique])
    sizes = np.array([(board_ids == q).sum() for q in unique])
    draw = np.random.default_rng(811378).integers(0, len(unique), (12000, len(unique)))
    boots = sums[draw].sum(axis=1) / sizes[draw].sum(axis=1, keepdims=True)
    return {
        "projects": len(samples),
        "represented_boards": len(unique),
        "observed_rival": int((y * rival).sum()),
        "metrics": measured,
        "paired_delta95": dict(
            zip(families, np.quantile(boots, [0.025, 0.975], axis=0).T.tolist(), strict=True)
        ),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("fit", "evaluate", "check"))
    a = p.parse_args()
    path = HERE / "weights.json"
    train = rows("development")
    beta = fit(train)
    fp = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    lock = {
        "development_capture": fp(EXP / "forecast/development.jsonl.gz"),
        "model": fp(HERE / "model.py"),
        "fitting_and_scoring": fp(Path(__file__)),
        "protocol": fp(HERE / "PROTOCOL.md"),
        "features": list(FEATURES),
        "weights": beta.tolist(),
        "development_projects": len(train),
    }
    if a.mode == "fit":
        if path.exists():
            assert json.loads(path.read_bytes()) == lock
        else:
            path.write_text(json.dumps(lock, indent=2) + "\n")
        return
    assert json.loads(path.read_bytes()) == lock
    report = {
        "simulator": summarize(rows("holdout"), beta),
        "humans": {k: summarize(v, beta) for k, v in human_rows().items()},
        "fit_sha256": fp(path),
    }
    s = report["simulator"]
    report["action_screen_gate"] = (
        s["paired_delta95"]["brier"][1] < 0
        and s["metrics"]["calibrated"]["rival_brier"] < s["metrics"]["structural"]["rival_brier"]
    )
    out = HERE / "summary.json"
    if a.mode == "evaluate":
        out.write_text(json.dumps(report, indent=2) + "\n")
    else:
        assert json.loads(out.read_bytes()) == report
    print(report, flush=True)


if __name__ == "__main__":
    main()
