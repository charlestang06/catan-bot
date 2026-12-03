"""Check what requiring both predicted signs contributes at the same sampled offers."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def main():
    source = HERE / "predictions.jsonl.gz"
    with gzip.open(source, "rt") as stream:
        records = list(map(json.loads, stream))
    boards = [r["board"] for r in json.loads((HERE / "boards.json").read_bytes())["boards"]]
    index = {board: i for i, board in enumerate(boards)}
    weights = np.zeros(len(boards), dtype=int)
    kept_value = np.zeros((len(boards), 3, 2))
    buckets = {}
    for r in records:
        proposer, recipient = r["predicted"]
        own_harm, partner_gain = proposer < 0, recipient > 0
        assert r["veto"] == (own_harm and partner_gain)
        w = r["weight"]
        d = np.array(r["observed"])
        i = index[r["board"]]
        weights[i] += w
        # Relative to always passing: credit send-minus-pass only when the
        # specified policy chooses to send. Nothing is refitted or replayed.
        for j, veto in enumerate((r["veto"], own_harm, partner_gain)):
            if not veto:
                kept_value[i, j] += w * d
        key = f"own_predicted_harm={own_harm},recipient_predicted_gain={partner_gain}"
        b = buckets.setdefault(
            key, dict(roots=0, weighted_opportunities=0, observed_sum=np.zeros(2))
        )
        b["roots"] += 1
        b["weighted_opportunities"] += w
        b["observed_sum"] += w * d
    for b in buckets.values():
        b["mean_send_minus_pass"] = (b.pop("observed_sum") / b["weighted_opportunities"]).tolist()
    rng = np.random.default_rng(199108935)
    selected = rng.integers(len(boards), size=(20000, len(boards)))
    out = {}
    for j, other in enumerate(("proposer_sign_only", "recipient_sign_only"), start=1):
        differences = kept_value[:, 0] - kept_value[:, j]
        mean = differences.sum(axis=0) / weights.sum()
        boot = differences[selected].sum(axis=1) / weights[selected].sum(axis=1)[:, None]
        ci = np.quantile(boot, [0.025, 0.975], axis=0)
        out["joint_rule_minus_" + other] = {
            name: dict(difference=float(mean[k]), whole_board_ci95=ci[:, k].tolist())
            for k, name in enumerate(("proposer", "recipient"))
        }
    result = dict(
        scope="Secondary paired diagnostic on learned-policy roots. Neither sign alone is a release candidate.",
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        groups=buckets,
        contrasts=out,
    )
    (HERE / "component-results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
