"""Freeze training-only trade weight; score the new public destination predictions."""

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "forecast"))
from capture import ARENA
from predictions import records, rel
from race import predict
from score import CELL_STRENGTH, cell, diff_summary, reliability, stratified_weights
from trade_model import predict_trade

from colonist_rl.adapters.observation_io import view_from_dict


def data(path):
    rows = []
    for board in records(path):
        me = board["seat"]
        for r in board["projects"]:
            v = view_from_dict(
                {
                    "format": "colonist-rl.observation",
                    "version": 1,
                    "observation": {**r["view"], "board": board["public_board"]},
                }
            )
            assert v.context.turn_owner == me
            y = 8
            event = r["first"]
            if event and event["offset"] < 8:
                y = (event["seat"] - me) % 4 + (4 if event["site"] != r["site"] else 0)
            a = predict(v, r["site"])
            b = predict_trade(v, r["site"])
            asmall = a["first_at_offset"]
            bsmall = b["first_at_offset"]
            row = {
                "board": board["board"],
                "field": board["field"],
                "seat": me,
                "site": r["site"],
                "turn": v.context.turn_number,
                "version": v.context.version,
                "roads": len(r["route"]),
                "rival_roads": r["contest"][0],
                "truth": y,
                "rival4": int(bool(event and event["offset"] < 4 and event["seat"] != me)),
                "rival8": int(y in (1, 2, 3, 5, 6, 7)),
                "first": event,
                "original": rel(a, me),
                "trade": rel(b, me),
                "original4": sum(asmall[1:4]),
                "trade4": sum(bsmall[1:4]),
                "acceptance": b["estimated_acceptance_by_offset"],
            }
            for k in ("original", "trade"):
                assert np.isclose(sum(row[k]), 1) and min(row[k]) >= 0
            assert np.isclose(
                sum(bsmall[i] for i in (1, 2, 3, 5, 6, 7)),
                sum(row["trade"][i] for i in (1, 2, 3, 5, 6, 7)),
            )
            rows.append(row)
    return rows


def pivot(rows, name, h):
    if h == 4:
        return np.array([r[name + "4"] for r in rows])
    return np.array([sum(r[name][i] for i in (1, 2, 3, 5, 6, 7)) for r in rows])


def fit(rows):
    result = {}
    for h in (4, 8):
        globalrate = np.mean([r["rival" + str(h)] for r in rows])
        all_cells = sorted({cell(r) for r in rows})
        by = {}
        for g in all_cells:
            subset = [r for r in rows if cell(r) == g]
            by[g] = float(
                (sum(r["rival" + str(h)] for r in subset) + CELL_STRENGTH * globalrate)
                / (len(subset) + CELL_STRENGTH)
            )
        result[str(h)] = {"prior": float(globalrate), "by_distance": by}
    old = pivot(rows, "original", 8)
    trade = pivot(rows, "trade", 8)
    y = np.array([r["rival8"] for r in rows])
    training = {
        str(w): float(np.square(old + w * (trade - old) - y).mean())
        for w in (0.0, 0.25, 0.5, 0.75, 1.0)
    }
    return {
        "weight": float(min(training, key=lambda k: (training[k], float(k)))),
        "development_rival8_brier": training,
        "distances": result,
    }


def freeze_identity():
    src = [
        HERE / "trade_model.py",
        Path(__file__).resolve(),
        HERE / "fresh.py",
        HERE / "PROTOCOL.md",
        HERE / "assignments.json",
        HERE.parent / "forecast/race.py",
        HERE.parent / "forecast/capture.py",
        HERE.parent / "forecast/development.jsonl.gz",
    ]
    return {
        str(p.relative_to(HERE.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in src
    }


def summarize(rows, cal, slots):
    weights = stratified_weights(rows, slots)
    alpha = cal["weight"]
    out = {}
    for h in (4, 8):
        truth = np.array([r["rival" + str(h)] for r in rows])
        raw = pivot(rows, "original", h)
        trade = pivot(rows, "trade", h)
        model = cal["distances"][str(h)]
        distance = np.array([model["by_distance"].get(cell(r), model["prior"]) for r in rows])
        methods = {
            "distance": distance,
            "original": raw,
            "full_trade": trade,
            "fitted_trade": raw + alpha * (trade - raw),
        }
        metrics = {}
        for name, x in methods.items():
            metrics[name] = {
                "brier": float(np.square(x - truth).mean()),
                "mean_risk": float(x.mean()),
                "zeros": int((x == 0).sum()),
                "rival_won_at_zero": int(truth[x == 0].sum()),
                "reliability": reliability(x, truth),
                "mean_absolute_change_from_original": float(np.abs(x - raw).mean()),
            }
        paired = {
            name + " minus " + ref: diff_summary(
                np.square(methods[name] - truth) - np.square(methods[ref] - truth), weights
            )
            for name in ("fitted_trade", "full_trade")
            for ref in ("original", "distance")
        }
        selected = methods["fitted_trade"]
        changes = np.abs(selected - raw) > 1e-9
        slices = {}
        for f in ("peers", "mixed"):
            take = np.array([r["field"] == f for r in rows])
            slices[f] = {
                "n": int(take.sum()),
                "rival_first": int(truth[take].sum()),
                "brier": {
                    name: float(np.square(vals[take] - truth[take]).mean())
                    for name, vals in methods.items()
                },
            }
        sample = sorted(
            range(len(rows)),
            key=lambda i: (-abs(selected[i] - raw[i]), rows[i]["board"], rows[i]["version"]),
        )[:6]
        out[str(h)] = {
            "n": len(rows),
            "rival_first": int(truth.sum()),
            "metrics": metrics,
            "paired": paired,
            "fields": slices,
            "changed_risks": int(changes.sum()),
            "higher": int((selected > raw + 1e-9).sum()),
            "higher_and_rival_won": int(truth[selected > raw + 1e-9].sum()),
            "largest_changes": [
                {
                    **{k: rows[i][k] for k in ("board", "seat", "turn", "site", "first")},
                    "original": float(raw[i]),
                    "fitted": float(selected[i]),
                    "truth": int(truth[i]),
                }
                for i in sample
            ],
        }
    y = np.eye(9)[[r["truth"] for r in rows]]
    old = np.asarray([r["original"] for r in rows])
    new = np.asarray([r["trade"] for r in rows])
    levels = {}
    x0 = np.square(old - y).sum(axis=1)
    for name, arr in (
        ("original", old),
        ("full_trade", new),
        ("fitted_trade", old + alpha * (new - old)),
    ):
        diff = np.square(arr - y).sum(axis=1)
        levels[name] = {"raw_brier9": float(diff.mean()), **diff_summary(diff - x0, weights)}
    return {
        "boards": len(slots),
        "projects": len(rows),
        "weight": alpha,
        "rival": out,
        "nine": levels,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("train", "run", "check", "replay"))
    a = p.parse_args()

    def dump(path, payload):
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    def store(path, rows):
        path.write_bytes(gzip.compress(b"".join(ARENA["encode"](r) + b"\n" for r in rows), mtime=0))

    lock = HERE / "freeze.json"
    dp = HERE / "development-predictions.jsonl.gz"
    if a.mode == "train":
        assert not lock.exists()
        learn = data(HERE.parent / "forecast/development.jsonl.gz")
        store(dp, learn)
        dump(
            lock,
            {
                "source": freeze_identity(),
                "fit": fit(learn),
                "development_journal": hashlib.sha256(dp.read_bytes()).hexdigest(),
            },
        )
        print(fit(learn)["weight"], flush=True)
        return
    reg = json.loads(lock.read_bytes())
    assert (
        reg["source"] == freeze_identity()
        and reg["development_journal"] == hashlib.sha256(dp.read_bytes()).hexdigest()
    )
    assert fit(records(dp)) == reg["fit"]
    jp = HERE / "fresh-predictions.jsonl.gz"
    if a.mode == "run":
        store(jp, data(HERE / "fresh.jsonl.gz"))
    stored = records(jp)
    if a.mode == "replay":
        assert ARENA["encode"](data(HERE / "fresh.jsonl.gz")) == ARENA["encode"](stored)
    sl = json.loads((HERE / "assignments.json").read_bytes())["schedule"]
    result = summarize(stored, reg["fit"], sl)
    out = HERE / "summary.json"
    if a.mode == "run":
        dump(out, result)
    assert ARENA["encode"](result) == ARENA["encode"](json.loads(out.read_bytes()))
    print(
        result["projects"],
        result["weight"],
        {h: result["rival"][h]["paired"]["fitted_trade minus original"] for h in ("4", "8")},
        flush=True,
    )


if __name__ == "__main__":
    main()
