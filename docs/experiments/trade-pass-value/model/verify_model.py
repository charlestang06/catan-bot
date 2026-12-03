"""Reconstruct every development feature and independently solve the weighted fit and folds."""

from __future__ import annotations

from dataclasses import replace
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
from pass_model import FEATURES, explain, features, load, predict_features, should_pass, veto


HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def weighted_solution(x, y, weights):
    # Use weighted augmented least squares. Intercept is not penalized.
    weights = weights / weights.sum()
    center = np.average(x, weights=weights, axis=0)
    scale = np.sqrt(np.average((x-center)**2, weights=weights, axis=0))
    scale[scale < 1e-10] = 1
    z = np.column_stack([np.ones(len(x)), (x-center)/scale])
    penalty = np.eye(z.shape[1]) * np.sqrt(0.5)
    penalty[0, 0] = 0
    augmented = np.vstack([z * np.sqrt(weights)[:, None], penalty])
    target = np.vstack([y * np.sqrt(weights)[:, None], np.zeros((len(penalty), 2))])
    coefficients = np.linalg.lstsq(augmented, target, rcond=None)[0]
    return lambda test_x: coefficients[0] + ((test_x-center)/scale) @ coefficients[1:]


def run():
    source = HERE / "development.jsonl.gz"
    with gzip.open(source, "rt") as stream:
        records = [json.loads(line) for line in stream]
    plan = json.loads((HERE / "boards.json").read_bytes())
    assert [r["job"] for r in records] == plan["jobs"]
    assert len({r["board"] for r in records}) == len(records) == 96
    assert load()["development_sha256"] == sha(source)
    all_x, all_y, weights, groups, fitted = [], [], [], [], []
    total_tapes = 0
    origins = []
    for board in records:
        for root in board["roots"]:
            view = view_from_dict(root["view"])
            actor = board["seat"]
            assert board["job"]["layout"] and view.context.actor == view.player_id == actor
            body = root["offer"]
            offer = TradeOffer("public-regression-audit", actor, body["recipient"], body["give"], body["receive"])
            assert (body != root["championship_offer"]) == (root["stratum"] == "disagree")
            reconstructed = features(view, offer)
            np.testing.assert_array_equal(reconstructed, root["features"])
            # IDs, versions and truncated history are irrelevant to this model.
            metadata_only = replace(view, context=replace(view.context, version=view.context.version + 17), events=())
            np.testing.assert_array_equal(features(metadata_only, offer), reconstructed)
            p = predict_features(reconstructed)
            details = explain(view, offer)
            assert list(details["features"]) == list(FEATURES)
            np.testing.assert_array_equal(p, [details["focal_send_minus_pass"], details["recipient_send_minus_pass"]])
            assert should_pass(view, offer) == details["pass"] == veto(p)
            totals = np.zeros(2)
            for tape in root["tapes"]:
                send, passed = tape["send"], tape["pass"]
                assert send["won"] == (send["winner"] == actor) and passed["won"] == (passed["winner"] == actor)
                for i, who in enumerate((actor, offer.recipient)):
                    totals[i] += int(send["winner"] == who) - int(passed["winner"] == who)
            assert root["sampling_weight"] == board["eligible_counts"][root["stratum"]]
            assert len(root["tapes"]) == 4
            all_y.append(totals/len(root["tapes"]))
            total_tapes += len(root["tapes"])
            all_x.append(reconstructed)
            weights.append(root["sampling_weight"])
            groups.append(board["board"])
            fitted.append(p)
            origins.append({"board": board["board"], "seat": actor, "turn": root["turn"],
                            "stratum": root["stratum"], "prefix_trace": root["trace"],
                            "public_hand": list(view.hand), "offer": body,
                            "accepted": root["tapes"][0]["send"]["accepted"],
                            "send_winners": [t["send"]["winner"] for t in root["tapes"]],
                            "pass_winners": [t["pass"]["winner"] for t in root["tapes"]]})
    x, y, w = np.asarray(all_x), np.asarray(all_y), np.asarray(weights)
    group = np.asarray(groups)
    independent = weighted_solution(x, y, w)(x)
    error = float(np.abs(np.asarray(fitted)-independent).max())
    assert error < 1e-12
    heldout = np.empty_like(y)
    folds = (group - records[0]["board"]) // 2 % 6
    for k in range(6):
        test = folds == k
        heldout[test] = weighted_solution(x[~test], y[~test], w[~test])(x[test])
    oof_pass = np.array([veto(pair) for pair in heldout])
    expected = json.loads((HERE / "development-results.json").read_text())["six_fold_out_of_board"]
    assert int(w[oof_pass].sum()) == expected["would_pass"]["weighted_opportunities"]
    np.testing.assert_allclose(np.sqrt(np.average((y-heldout)**2, weights=w, axis=0)), expected["weighted_rmse"], rtol=1e-12)
    # Effect of carrying out just the held-out selected decision, then resuming learned play.
    # Negative of send-minus-pass for the offers the OOF gate would suppress.
    weighted_delta = -w[:,None] * oof_pass[:,None] * y
    per_board = np.array([[w[group == b["board"]].sum(), *weighted_delta[group == b["board"]].sum(axis=0)]
                          for b in records])
    rng = np.random.default_rng(199103985)
    draws = rng.integers(len(records), size=(20000, len(records)))
    sums = per_board[draws].sum(axis=1)
    intervals = np.quantile(sums[:,1:] / sums[:,:1], [.025, .975], axis=0).T
    total = per_board.sum(axis=0)
    result = {"development_boards":len(records), "roots":len(all_x), "pairs":total_tapes,
              "sum_inclusion_weights":int(w.sum()), "metadata_invariance_checks":len(all_x),
              "largest_independent_fit_error":error,
              "oof_single_decision_change_per_opportunity":dict(targets=["focal", "recipient"],
                      point=(total[1:]/total[0]).tolist(), board_ci95=intervals.tolist()),
              "sha256":{p.name:sha(p) for p in (source, HERE/"boards.json", HERE/"coefficients.json",
                                                 HERE/"development-results.json", Path(__file__))}}
    if oof_pass.any():
        i = min(np.flatnonzero(oof_pass), key=lambda j: (origins[j]["board"], origins[j]["turn"]))
        result["first_out_of_fold_pass"] = {**origins[i], "estimated_send_minus_pass": heldout[i].tolist(),
                                            "realized_send_minus_pass": y[i].tolist()}
    (HERE/"development-verification.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
