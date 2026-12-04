"""Fit competing-rival forecasts and evaluate calibration on untouched test boards."""

import argparse
import gzip
import hashlib
import json
import runpy
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NAMES = ("points_cards", "resources_order", "routes")
FIXED = ("championship", "dice_geometry")


def unpack(boards):
    x, y, geometry, groups = [], [], [], []
    for i, board in enumerate(boards):
        for j, end in enumerate(board["ends"]):
            x.append(end["x"])
            geometry.append(end["geometry"])
            y.append(board["final_class"] if j == len(board["ends"]) - 1 else 0)
            groups.append(i)
    return np.array(x), np.array(y), np.array(geometry), np.array(groups)


def design(raw, name):
    v, d, h, distance, production = raw[:, :, :5].transpose(2, 0, 1)
    cards = np.minimum(d, 5)
    cols = [v, np.maximum(v - 5, 0), np.maximum(v - 7, 0), cards, v * cards]
    if name in ("resources_order", "routes"):
        cols.extend(
            (
                np.minimum(h, 16),
                np.maximum(np.minimum(h, 16) - 7, 0),
                distance,
                production,
                v * np.minimum(h, 16),
            )
        )
    if name == "routes":
        cols.extend(raw[:, :, 5:].transpose(2, 0, 1))
    return np.stack(cols, axis=2)


def probabilities(x, beta):
    logits = np.column_stack((np.zeros(len(x)), x @ beta))
    exponents = np.exp(logits - logits.max(axis=1, keepdims=True))
    return exponents / exponents.sum(axis=1, keepdims=True)


def standardized(z, center, scale):
    return np.concatenate((np.ones(z.shape[:2] + (1,)), (z - center) / scale), axis=2)


def train(raw, y, groups, name, penalty):
    z = design(raw, name)
    center = z.mean(axis=(0, 1))
    scale = z.std(axis=(0, 1))
    scale[scale < 1e-6] = 1
    x = standardized(z, center, scale)
    counts = np.bincount(groups)
    weight = (len(y) / len(counts)) / counts[groups]
    k = x.shape[-1]
    beta = np.zeros(k)
    beta[0] = -4
    ridge = np.eye(k) * penalty
    ridge[0, 0] = 0
    labels = np.eye(4)[y][:, 1:]

    def objective(b):
        p = probabilities(x, b)[np.arange(len(x)), y]
        return -np.dot(weight, np.log(np.maximum(p, 1e-15))) + 0.5 * b @ ridge @ b

    for _ in range(60):
        p = probabilities(x, beta)[:, 1:]
        grad = np.einsum("n,nj,njk->k", weight, p - labels, x) + ridge @ beta
        mean = (p[:, :, None] * x).sum(axis=1)
        flat = x.reshape(-1, k)
        curvature = flat.T @ (flat * (weight[:, None] * p).reshape(-1, 1))
        curvature -= mean.T @ (mean * weight[:, None])
        step = np.linalg.solve(curvature + ridge + np.eye(k) * 1e-9, grad)
        if max(abs(step)) < 1e-7:
            break
        value = objective(beta)
        rate = 1.0
        while rate > 1e-7 and objective(beta - rate * step) > value + 1e-10:
            rate *= 0.5
        if rate <= 1e-7:
            raise RuntimeError("Newton update did not decrease held-in loss")
        beta -= rate * step
    else:
        raise RuntimeError("Risk model did not converge")
    return {
        "beta": beta.tolist(),
        "center": center.tolist(),
        "scale": scale.tolist(),
        "ridge": penalty,
    }


def fitted(model, x, name):
    z = standardized(design(x, name), np.array(model["center"]), np.array(model["scale"]))
    return probabilities(z, np.array(model["beta"]))


def joint(conditional):
    assert np.all((conditional >= 0) & (conditional <= 1))
    survival = np.cumprod(1 - conditional, axis=1)
    ordered = np.column_stack((np.ones(len(conditional)), survival[:, :-1])) * conditional
    return np.column_stack((survival[:, -1], ordered))


def fixed_predictions(x, geometry):
    prior = runpy.run_path(str(HERE.parents[1] / "v8-mid-late-priorities/transfer.py"))[
        "fit_human"
    ]()
    buckets = {(int(v), int(d)) for v, d in x[:, :, :2].reshape(-1, 2)}
    risks = {key: prior(*key)[1] for key in buckets}
    p = np.array([[risks[int(seat[0]), int(seat[1])] for seat in turn] for turn in x])
    return {"championship": joint(p), "dice_geometry": joint(geometry)}


def losses(p, y, groups, n):
    assert np.allclose(p.sum(axis=1), 1)
    logloss = -np.log(np.maximum(p[np.arange(len(p)), y], 1e-15))
    brier = (1 - p[:, 0] - (y > 0)) ** 2
    counts = np.bincount(groups, minlength=n)
    return np.stack(
        [np.bincount(groups, weights=arr, minlength=n) / counts for arr in (logloss, brier)], axis=1
    )


def rank_credit(values, y):
    positive = y != 0
    top = values[positive] == values[positive].max(axis=1, keepdims=True)
    return float((top[np.arange(len(top)), y[positive] - 1] / top.sum(axis=1)).sum())


def report(boards, x, y, groups, predictions):
    n = len(boards)
    results, per_board = {}, {}
    max_vp = x[:, :, 0].max(axis=1)
    for name, p in predictions.items():
        per_board[name] = losses(p, y, groups, n)
        calibration = {}
        for bucket, mask in [
            ("0_to_6", max_vp < 7),
            ("7", max_vp == 7),
            ("8", max_vp == 8),
            ("9_plus", max_vp >= 9),
        ]:
            calibration[bucket] = {
                "turns": int(sum(mask)),
                "wins": int(sum(y[mask] > 0)),
                "risk": float(np.mean(1 - p[mask, 0])) if mask.any() else None,
            }
        results[name] = {
            "board_logloss": float(per_board[name][:, 0].mean()),
            "board_brier": float(per_board[name][:, 1].mean()),
            "winning_rival_credit": rank_credit(p[:, 1:], y),
            "calibration": calibration,
        }
    strata = {}
    for i, b in enumerate(boards):
        strata.setdefault((b["field"], b["seat"]), []).append(i)
    rng = np.random.default_rng(811207)
    pairwise = {}
    for other in (*FIXED, *NAMES[:-1]):
        diff = per_board["routes"] - per_board[other]
        est = (
            sum(diff[rng.choice(ix, size=(12000, len(ix)))].sum(axis=1) for ix in strata.values())
            / n
        )
        pairwise[other] = {
            "delta_logloss_and_brier": diff.mean(axis=0).tolist(),
            "ci95_lower_upper": np.quantile(est, [0.025, 0.975], axis=0).tolist(),
        }
    raw_threat = 0.26 * x[:, :, 0] + 0.035 * x[:, :, 1]
    fields = {}
    for field in ("peers", "mixed"):
        mask = [b["field"] == field for b in boards]
        fields[field] = {name: vals[mask].mean(axis=0).tolist() for name, vals in per_board.items()}
    return {
        "boards": n,
        "turns": len(y),
        "opponent_wins": int(sum(y != 0)),
        "models": results,
        "additional_rank_credit": {
            "visible_vp": rank_credit(x[:, :, 0], y),
            "stock_robber_threat": rank_credit(raw_threat, y),
        },
        "routes_minus_other": pairwise,
        "lineup_logloss_brier": fields,
    }


def evaluate(boards):
    a, b, c = boards[:256], boards[256:384], boards[384:]
    for split in (a, b, c):
        assert {
            sum(r["field"] == f and r["seat"] == s for r in split)
            for f in ("peers", "mixed")
            for s in range(4)
        } == {len(split) // 8}
    train_x, train_y, _, tg = unpack(a)
    val_x, val_y, _, vg = unpack(b)
    comb_x, comb_y, _, cg = unpack(a + b)
    x, y, geometry, groups = unpack(c)
    preds = fixed_predictions(x, geometry)
    model_files, tune = {}, {}
    for name in NAMES:
        tuning = {}
        for penalty in (1, 8, 32):
            model = train(train_x, train_y, tg, name, penalty)
            pr = fitted(model, val_x, name)
            tuning[penalty] = float(losses(pr, val_y, vg, len(b))[:, 0].mean())
        ridge = min(tuning, key=lambda p: (tuning[p], -p))
        tune[name] = {str(key): value for key, value in tuning.items()}
        model_files[name] = train(comb_x, comb_y, cg, name, ridge)
        preds[name] = fitted(model_files[name], x, name)
    return {
        "splits": [
            (
                len(part),
                sum(len(r["ends"]) for r in part),
                sum(bool(r["final_class"]) for r in part),
            )
            for part in (a, b, c)
        ],
        "validation": tune,
        "models": model_files,
        "test": report(c, x, y, groups, preds),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["run", "check"])
    mode = p.parse_args().mode
    raw = gzip.decompress((HERE / "end-turns.jsonl.gz").read_bytes())
    result = evaluate([json.loads(s) for s in raw.splitlines()])
    result["journal_sha256"] = hashlib.sha256(raw).hexdigest()
    path = HERE / "results.json"
    encoded = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if mode == "run":
        path.write_text(encoded)
    else:
        assert json.loads(path.read_bytes()) == json.loads(encoded)
    print(
        json.dumps(
            {
                name: [r["board_logloss"], r["board_brier"], r["winning_rival_credit"]]
                for name, r in result["test"]["models"].items()
            }
        )
    )


if __name__ == "__main__":
    main()
