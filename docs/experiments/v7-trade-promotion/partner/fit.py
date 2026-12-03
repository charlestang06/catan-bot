"""Fit the preregistered recipient model with a board-separated validation set."""

import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from policy import FEATURES


HERE = Path(__file__).resolve().parent
PROTOCOL = HERE / "protocol.json"


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(panel):
    with gzip.open(HERE / (panel + ".jsonl.gz"), "rt") as f:
        return list(map(json.loads, f))


def fit():
    cases = read("fit")
    assert [b["board"] for b in cases] == list(range(199205000, 199205048))
    x, y, weight = [], [], []
    for b in cases:
        for root in b["origins"]:
            rows = root["rows"]
            for r in rows:
                x.append(r["features"])
                y.append(r["accepted"])
                weight.append(1 / len(rows))
    x, y, w = np.asarray(x), np.array(y, dtype=float), np.asarray(weight)
    center = np.average(x, axis=0, weights=w)
    scale = np.sqrt(np.average((x - center) ** 2, axis=0, weights=w))
    scale = np.where(scale > 1e-9, scale, 1)
    design = np.column_stack([np.ones(len(x)), (x - center) / scale])
    const = np.average(y, weights=w)
    beta = np.zeros(design.shape[1])
    beta[0] = np.log(const / (1 - const))
    penalty = np.eye(len(beta))
    penalty[0, 0] = 0

    def nll(b):
        l = design @ b
        return float(w @ (np.logaddexp(0, l) - y * l) + 0.5 * b @ penalty @ b)

    for _ in range(80):
        eta = np.clip(design @ beta, -40, 40)
        p = 1 / (1 + np.exp(-eta))
        grad = design.T @ (w * (p - y)) + penalty @ beta
        hessian = design.T @ ((w * p * (1 - p))[:, None] * design) + penalty
        change = np.linalg.solve(hessian, grad)
        if np.max(abs(grad)) < 1e-8:
            break
        previous = nll(beta)
        for j in range(25):
            stepped = beta - change * (0.5**j)
            if nll(stepped) <= previous + 1e-12:
                beta = stepped
                break
        else:
            raise RuntimeError("Logistic line search failed")
    assert np.max(abs(grad)) < 1e-7
    return dict(
        features=FEATURES,
        center=center.tolist(),
        scale=scale.tolist(),
        slope=beta[1:].tolist(),
        intercept=float(beta[0]),
        train_frequency=float(const),
        boards=len(cases),
        origins=sum(len(b["origins"]) for b in cases),
        safe_recipient_rows=len(y),
        gradient_max=float(np.max(abs(grad))),
        data_sha256=sha(HERE / "fit.jsonl.gz"),
        protocol_sha256=sha(PROTOCOL),
        sources={p: sha(HERE / p) for p in ("collect.py", "policy.py", "fit.py")},
    )


if __name__ == "__main__":
    out = json.dumps(fit(), indent=2, sort_keys=True) + "\n"
    dest = HERE / "coefficients.json"
    if dest.exists():
        assert dest.read_text() == out, "locked coefficients differ"
    dest.write_text(out)
    print(sha(dest), flush=True)
