"""Score pre-action site predictions on boards excluded from calibration."""

import argparse
import hashlib
import json
from collections import Counter
from itertools import pairwise

import numpy as np
from capture import HERE
from predictions import records

SMOOTH = 0.01
CELL_STRENGTH = 12.0
BINS = (0.0, 0.05, 0.15, 0.30, 0.50, 0.70, 1.000001)
NAMES = ("prior", "distance", "structural", "calibrated")
TYPES = ("own_exact", "rival_exact", "own_adjacent", "rival_adjacent", "open")


def cell(r):
    return f"{min(2, r['roads'])},{min(2, r['rival_roads'])}"


def first_by(r, t):
    return int(r["first"] is not None and r["first"]["offset"] < t)


def fit(rows):
    y = np.array([r["truth"] for r in rows])
    all_n = np.bincount(y, minlength=9)
    prior = (all_n + 0.5) / (len(rows) + 4.5)
    priort = sum(first_by(r, 4) for r in rows) / len(rows)
    cells = {}
    for k in {cell(r) for r in rows}:
        subset = [r for r in rows if cell(r) == k]
        counts = np.bincount([r["truth"] for r in subset], minlength=9)
        cells[k] = {
            "n": len(subset),
            "p": ((counts + CELL_STRENGTH * prior) / (len(subset) + CELL_STRENGTH)).tolist(),
            "by4": (sum(first_by(r, 4) for r in subset) + CELL_STRENGTH * priort)
            / (len(subset) + CELL_STRENGTH),
        }
    candidate = np.asarray([r["nine"] for r in rows])
    # In ties pick the smaller global-prior share, preserving the structural estimate.
    choices = []
    for fraction in np.linspace(0, 1, 21):
        mix = (1 - fraction) * candidate + fraction * prior
        p = (1 - SMOOTH) * mix + SMOOTH / 9
        choices.append(float(-np.log(p[np.arange(len(rows)), y]).mean()))
    winner = int(np.argmin(choices))
    return {
        "global": prior.tolist(),
        "by4": priort,
        "cells": dict(sorted(cells.items())),
        "prior_share": winner / 20,
        "training_n": len(rows),
        "development_logloss_by_mixture": choices,
    }


def forecasts(r, fit):
    raw = np.asarray(r["nine"])
    prior = np.asarray(fit["global"])
    group = fit["cells"].get(cell(r), {"p": prior, "by4": fit["by4"]})
    lam = fit["prior_share"]
    return {
        "prior": (prior, fit["by4"]),
        "distance": (np.asarray(group["p"]), group["by4"]),
        "structural": (raw, sum(r["turn_mass"][:4])),
        "calibrated": (
            (1 - lam) * raw + lam * prior,
            (1 - lam) * sum(r["turn_mass"][:4]) + lam * fit["by4"],
        ),
    }


def types(p):
    return np.column_stack(
        (p[:, 0], p[:, 1:4].sum(axis=1), p[:, 4], p[:, 5:8].sum(axis=1), p[:, 8])
    )


def metrics(rows, fit):
    y = np.array([r["truth"] for r in rows])
    labels = np.eye(9)[y]
    typed = types(labels)
    rival_y = typed[:, 1] + typed[:, 3]
    result = {}
    for name in NAMES:
        choices = [forecasts(r, fit)[name] for r in rows]
        raw = np.asarray([c[0] for c in choices])
        p = (1 - SMOOTH) * raw + SMOOTH / 9
        typed_p = types(raw)
        rival = typed_p[:, 1] + typed_p[:, 3]
        by4 = np.array([c[1] for c in choices])
        values = {
            "logloss9": -np.log(p[np.arange(len(rows)), y]),
            "brier9": np.square(p - labels).sum(axis=1),
            "brier_rival": np.square(rival - rival_y),
            "brier_own_exact": np.square(raw[:, 0] - typed[:, 0]),
            "brier_any_by4": np.square(by4 - [first_by(r, 4) for r in rows]),
            "brier_any_by8": np.square(raw[:, 8] - labels[:, 8]),
        }
        result[name] = (values, typed_p, rival)
    result["v8_contest"] = (
        {"brier_rival": np.square(np.array([r["contest"] for r in rows]) - rival_y)},
        None,
        np.array([r["contest"] for r in rows]),
    )
    return result, typed, rival_y


def stratified_weights(rows, slots):
    board_order = [s["board"] for s in slots]
    grouped = {
        (f, s): [i for i, r in enumerate(slots) if r["field"] == f and r["seat"] == s]
        for f in ("peers", "mixed")
        for s in range(4)
    }
    rng = np.random.default_rng(811379)
    table = np.zeros((2500, len(slots)), dtype=int)
    for ids in grouped.values():
        ds = rng.choice(ids, (len(table), len(ids)))
        np.add.at(table, (np.repeat(np.arange(len(table)), len(ids)), ds.ravel()), 1)
    indices = [board_order.index(r["board"]) for r in rows]
    return table[:, indices]


def diff_summary(d, w):
    boot = (w @ d) / w.sum(axis=1)
    return {
        "delta": float(d.mean()),
        "paired95_board_interval": np.quantile(boot, [0.025, 0.975]).tolist(),
    }


def reliability(probs, labels):
    out = []
    for a, b in pairwise(BINS):
        take = (probs >= a) & (probs < b)
        if take.any():
            out.append(
                {
                    "range": [a, min(b, 1.0)],
                    "n": int(take.sum()),
                    "mean_prediction": float(probs[take].mean()),
                    "observed": float(labels[take].mean()),
                }
            )
    return out


def summarize(rows, fit, slots):
    vals, truth, ry = metrics(rows, fit)
    w = stratified_weights(rows, slots)
    by_model = {}
    for n, (values, p, rival) in vals.items():
        summary = {k: float(v.mean()) for k, v in values.items()}
        positive, negative = rival[ry > 0], rival[ry == 0]
        if len(positive) and len(negative):
            comparisons = positive[:, None] - negative
            summary["auc_rival"] = float(((comparisons > 0) + 0.5 * (comparisons == 0)).mean())
        summary["rival_reliability"] = reliability(rival, ry)
        if p is not None:
            raw = np.array([forecasts(r, fit)[n][0] for r in rows])
            y = np.array([r["truth"] for r in rows])
            close = y < 8
            seats = raw[:, :4] + raw[:, 4:8]
            ranks = seats == seats.max(axis=1, keepdims=True)
            # Among observed closures all four owners are eligible, including target owner.
            summary["seat_accuracy_given_closure"] = float(
                (ranks[np.arange(len(rows)), y % 4] / ranks.sum(axis=1))[close].mean()
            )
            top_rival = seats[:, 1:] == seats[:, 1:].max(axis=1, keepdims=True)
            if len(positive):
                ii = np.flatnonzero(ry)
                summary["rival_seat_accuracy_given_rival_first"] = float(
                    (top_rival[ii, y[ii] % 4 - 1] / top_rival[ii].sum(axis=1)).mean()
                )
            summary["predicted_fraction_by_outcome"] = dict(zip(TYPES, p.mean(axis=0).tolist()))
            summary["own_exact_reliability"] = reliability(p[:, 0], truth[:, 0])
        by_model[n] = summary
    comparisons = {}
    for n in ("structural", "calibrated"):
        for base in ("prior", "distance", "v8_contest"):
            comparisons[n + " minus " + base] = {
                k: diff_summary(vals[n][0][k] - v, w) for k, v in vals[base][0].items()
            }
    legacy = [r for r in rows if r["legacy_own"] is not None]
    ly = [
        bool(
            r["first"]
            and r["first"]["seat"] == r["seat"]
            and r["first"]["site"] == r["site"]
            and r["first"]["offset"] <= 8
        )
        for r in legacy
    ]
    legacy_summary = {"applicable_paid_roads": len(legacy), "exact_by_offset8": sum(ly)}
    if legacy:
        legacy_summary["v7_brier_on_own_native_scope"] = float(
            np.square(np.array([r["legacy_own"] for r in legacy]) - ly).mean()
        )
        y7 = [r["truth"] == 0 for r in legacy]
        legacy_summary["structural_brier_own_through_offset7"] = float(
            np.square(np.array([r["nine"][0] for r in legacy]) - y7).mean()
        )
        legacy_summary["exact_on_added_owned_turn_offset8"] = sum(ly) - sum(y7)
    subgroup = {}
    for name, f in (
        ("remembered", lambda r: r["source"] == "remembered"),
        ("contested_alternative", lambda r: r["source"] == "contested_alternative"),
        ("best", lambda r: r["source"] == "best"),
        ("stock_road", lambda r: r["default_move"][0] == "BUILD_ROAD"),
        ("stock_settlement", lambda r: r["default_move"][0] == "BUILD_SETTLEMENT"),
        ("peers", lambda r: r["field"] == "peers"),
        ("mixed", lambda r: r["field"] == "mixed"),
    ):
        take = np.array([f(r) for r in rows])
        if take.any():
            subgroup[name] = {
                "projects": int(take.sum()),
                "rival_first": int(ry[take].sum()),
                "rival_brier": {n: float(vals[n][0]["brier_rival"][take].mean()) for n in vals},
            }
    return {
        "boards": len(slots),
        "boards_with_projects": len({r["board"] for r in rows}),
        "projects": len(rows),
        "observed_counts": dict(zip(TYPES, truth.sum(axis=0).astype(int).tolist())),
        "relative_seat_counts_exact_adjacent_open": np.bincount(
            [r["truth"] for r in rows], minlength=9
        ).tolist(),
        "first_by_four": sum(first_by(r, 4) for r in rows),
        "first_by_eight": sum(first_by(r, 8) for r in rows),
        "open_at_eight_then_settled": sum(
            bool(r["first"] and r["first"]["offset"] >= 8) for r in rows
        ),
        "early_terminal_open": sum(r["truth"] == 8 and r["end_offset"] < 7 for r in rows),
        "timing_counts": dict(
            sorted(Counter(r["first"]["offset"] for r in rows if r["truth"] != 8).items())
        ),
        "zero_raw_support_observed": sum(r["nine"][r["truth"]] == 0 for r in rows),
        "models": by_model,
        "paired_differences": comparisons,
        "legacy_own_forecast": legacy_summary,
        "subgroups": subgroup,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("run", "check"))
    a = p.parse_args()
    manifest = json.loads((HERE / "assignments.json").read_bytes())
    rows = {
        part: records(HERE / (part + "-predictions.jsonl.gz"))
        for part in ("development", "holdout")
    }
    fitted = fit(rows["development"])
    summary = {
        part: summarize(data, fitted, manifest["schedules"][part]) for part, data in rows.items()
    }
    receipt = {
        "SHA256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [
                HERE / name
                for name in (
                    "assignments.json",
                    "race.py",
                    "PROTOCOL.md",
                    "development.jsonl.gz",
                    "holdout.jsonl.gz",
                    "development-actions.jsonl.gz",
                    "holdout-actions.jsonl.gz",
                    "development-predictions.jsonl.gz",
                    "holdout-predictions.jsonl.gz",
                    "capture.py",
                    "actions.py",
                    "predictions.py",
                    "score.py",
                )
            ]
        }
    }
    for name, data in (
        ("calibration.json", fitted),
        ("summary.json", summary),
        ("evidence.json", receipt),
    ):
        actual = json.dumps(data, indent=2, sort_keys=True) + "\n"
        path = HERE / name
        if a.mode == "run":
            path.write_text(actual)
        assert actual == path.read_text()
    h = summary["holdout"]
    print(
        h["projects"],
        h["observed_counts"],
        [(n, h["models"][n]["brier_rival"]) for n in (*NAMES, "v8_contest")],
        flush=True,
    )


if __name__ == "__main__":
    main()
