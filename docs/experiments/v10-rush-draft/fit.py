"""Fit the archived 70-game development split, then report the untouched 35-game audit."""

import gzip
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from colonist_rl.board import BoardSpec, Port
from colonist_rl.planner.v10_rush_draft import FEATURES, pair_features

DIRECTORY = Path(__file__).resolve().parent
DATA = DIRECTORY.parent / "tournament-replays-2026-12-02/data"
# A priori standardized log-odds effects. Human outcomes can adjust all coefficients,
# with a fixed ridge penalty sized for 70 independent four-seat games.
PRIOR = np.array([0.18, 0.12, 0.22, 0.16, 0.13, 0.08, 0.07, 0.06, -0.06])
RIDGE = 0.9


def from_replay(row):
    tiles = sorted(row["board"]["tiles"], key=lambda t: (t[1], t[0]))
    coords = [((x - y // 3) // 2, y // 3) for x, y, _, _ in tiles]
    board = BoardSpec.from_hexes(
        coords, [r.upper() for _, _, r, _ in tiles], [n for *_, n in tiles]
    )
    index = {xy: i for i, xy in enumerate(board.vertices)}
    ports = tuple(
        Port(
            (index[tuple(a)], index[tuple(b)]),
            None if r == "generic" else r.upper(),
            3 if r == "generic" else 2,
        )
        for r, a, b in row["board"]["ports"]
    )
    return replace(board, ports=ports)


def load():
    with gzip.open(DATA / "champs-s35-d1-scores.json.gz") as f:
        picks = {g["id"]: g for g in json.load(f)["games"]}
    split = json.loads(
        (DIRECTORY.parent / "trade-scorer-replay/tournament-spending/split.json").read_text()
    )
    data = {k: [] for k in ("development", "evaluation")}
    with gzip.open(DATA / "champs-s35-d1.jsonl.gz") as f:
        catalog = json.loads(next(f))
        assert len(catalog["games"]) == len(picks) == 105
        for line in f:
            row = json.loads(line)
            gid = row["id"]
            game = picks[gid]
            board = from_replay(row)
            before, after = [], []
            for seat in range(1, 5):
                first, second = [p for p in game["picks"] if p["seat"] == seat]
                for pick in (first, second):
                    actual = sorted(
                        (t.resource, t.number)
                        for t, corners in zip(board.tiles, board.tile_vertices, strict=True)
                        if pick["vertex"] in corners
                    )
                    assert actual == sorted(tuple(t) for t in pick["human_faces"])
                before.append(first["vertex"])
                after.append(second["vertex"])
            scores = dict(row["scoresBySeat"])
            winner = row["winner"]
            assert scores[winner] >= 10 and all(
                scores[winner] > scores[s] for s in scores if s != winner
            )
            (group,) = [k for k in data if gid in split[k]]
            data[group].append((gid, pair_features(board, before, after), winner - 1))
    assert [len(data[k]) for k in ("development", "evaluation")] == [70, 35]
    return data


def norm_rows(rows):
    return rows - rows.mean(1, keepdims=True)


def probabilities(logits):
    probs = np.exp(logits - logits.max(axis=1, keepdims=True))
    return probs / probs.sum(1, keepdims=True)


def fit(data):
    observed = np.array([x for _, x, _ in data])
    scale = norm_rows(observed).std(axis=(0, 1)).clip(1e-5)
    x = norm_rows(observed) / scale
    y = np.array([winner for _, _, winner in data])
    coeff = PRIOR.copy()
    for _ in range(24):
        p = probabilities(x @ coeff)
        expected = np.einsum("ns,nsf->nf", p, x)
        error = (expected - x[np.arange(len(x)), y]).mean(0) + RIDGE * (coeff - PRIOR)
        centered = x - expected[:, None, :]
        hess = np.einsum("ns,nsf,nsg->fg", p, centered, centered) / len(x) + RIDGE * np.eye(
            x.shape[-1]
        )
        coeff -= np.linalg.solve(hess, error)
        if np.linalg.norm(error) < 1e-10:
            break
    return coeff / scale, PRIOR / scale


def summary(data, coeff):
    x = np.array([x for _, x, _ in data])
    y = np.array([winner for _, _, winner in data])
    p = probabilities(x @ coeff)
    return {
        "boards": len(x),
        "top1": int((p.argmax(1) == y).sum()),
        "winner_log_loss": float(-np.log(p[np.arange(len(y)), y]).mean()),
        "mean_winner_probability": float(p[np.arange(len(y)), y].mean()),
    }


def main():
    data = load()
    fitted, prior = fit(data["development"])
    report = {
        "features": FEATURES,
        "coefficients": fitted.round(9).tolist(),
        "ridge": RIDGE,
        "standardized_prior": list(PRIOR),
        "diagnostics": {},
    }
    pips = np.zeros_like(fitted)
    pips[0] = prior[0]
    for split, rows in data.items():
        report["diagnostics"][split] = {
            name: summary(rows, co)
            for name, co in (("fitted", fitted), ("prior", prior), ("gross_pips", pips))
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
