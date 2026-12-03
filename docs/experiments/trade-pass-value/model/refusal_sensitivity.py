"""Post hoc development sensitivity to assigning a zero win effect to every refused offer."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from fit import fit, flatten
from pass_model import FEATURES, predict, veto


HERE = Path(__file__).resolve().parent


def pass_changes(rows, base, alternative):
    before = np.array([veto(d) for d in base])
    after = np.array([veto(d) for d in alternative])
    w = np.array([r["weight"] for r in rows])
    delta = np.asarray(alternative) - np.asarray(base)
    return {"base_pass_roots": int(before.sum()), "zero_refusal_pass_roots": int(after.sum()),
            "base_pass_opportunities": int(w[before].sum()), "zero_refusal_pass_opportunities": int(w[after].sum()),
            "pass_to_send_root_count": int((before & ~after).sum()), "send_to_pass_root_count": int((~before & after).sum()),
            "pass_to_send_weighted_opportunities": int(w[before & ~after].sum()),
            "send_to_pass_weighted_opportunities": int(w[~before & after].sum()),
            "mean_weighted_prediction_change": np.average(delta, weights=w, axis=0).tolist(),
            "max_absolute_prediction_change_at_a_root": abs(delta).max(axis=0).tolist()}


def run():
    data = HERE / "development.jsonl.gz"
    with gzip.open(data, "rt") as stream:
        boards = list(map(json.loads, stream))
    original = flatten(boards)
    altered = [{**row, "target": row["target"] if row["accepted"] else np.zeros(2)} for row in original]
    altered_tapes = []
    total_refused = 0
    for b in boards:
        for root in b["roots"]:
            assert len({t["send"]["accepted"] for t in root["tapes"]}) == 1
            for tape in root["tapes"]:
                if tape["send"]["accepted"]:
                    continue
                total_refused += 1
                send, passed = tape["send"]["winner"], tape["pass"]["winner"]
                if send != passed:
                    targets = [int(send==p)-int(passed==p) for p in (b["seat"],root["offer"]["recipient"])]
                    altered_tapes.append(dict(board=b["board"], turn=root["turn"], stratum=root["stratum"],
                                              weight=root["sampling_weight"], tape=tape["seed"], send_winner=send,
                                              pass_winner=passed, original_send_minus_pass_targets=targets))
    frozen_path = HERE / "coefficients.json"
    frozen = json.loads(frozen_path.read_bytes())
    model = fit(altered)
    base = np.array([predict(row["features"], frozen) for row in original])
    alt = np.array([predict(row["features"], model) for row in original])
    first = boards[0]["board"]
    folds = np.array([((r["board"] - first)//2) % 6 for r in original])
    oof = np.empty_like(base)
    alt_oof = np.empty_like(base)
    for f in range(6):
        bfit = fit([r for k,r in zip(folds,original,strict=True) if k!=f])
        afit = fit([r for k,r in zip(folds,altered,strict=True) if k!=f])
        for i in np.flatnonzero(folds==f):
            oof[i] = predict(original[i]["features"],bfit)
            alt_oof[i] = predict(original[i]["features"],afit)
    differences = (np.array(model["slopes"])-np.array(frozen["slopes"])).tolist()
    write = {
        "scope": "Post hoc development sensitivity. Assign all refused paired futures zero own and recipient win difference and repeat the fixed regression. All recorded terminal game results and the prespecified candidate retain their original values.",
        "original_fit_sha256": hashlib.sha256(frozen_path.read_bytes()).hexdigest(),
        "development_archive_sha256": hashlib.sha256(data.read_bytes()).hexdigest(), "targets": ["focal", "recipient"],
        "refused_pairs": total_refused, "refused_roots": sum(not row["accepted"] for row in original),
        "different_winner_tapes": altered_tapes,
        "number_of_nonzero_refusal_labels_per_target": np.count_nonzero(
            np.array([r["original_send_minus_pass_targets"] for r in altered_tapes]).reshape(-1,2), axis=0).tolist(),
        "original_intercepts": frozen["intercepts"], "sensitivity_intercepts": model["intercepts"],
        "change_in_standardized_slopes": dict(zip(FEATURES, differences, strict=True)),
        "full_fit": pass_changes(original, base, alt), "six_fold": pass_changes(original, oof, alt_oof),
    }
    (HERE / "refusal-sensitivity.json").write_text(json.dumps(write, indent=2) + "\n")
    return write


if __name__ == "__main__":
    print(json.dumps(run(),indent=2))
