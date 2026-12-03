"""Evaluate paired offer effects and a frequency-matched random veto on held-out roots."""

import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent / "model"
sys.path.insert(0, str(MODEL))
import pass_model
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer


def estimates(rows):
    """Sum per-board sufficient statistics, retaining all sampled roots and tapes."""
    # Each row is a board sum for one of two target players. Recompute the random
    # rule's veto probability on each bootstrap draw so it always matches the gate.
    w, v, d, vd = (rows[..., i] for i in range(4))
    return np.stack((-vd / w, (d - vd) / w, ((v / w) * d - vd) / w), axis=-1)


def summarize():
    path = HERE / "cases.jsonl.gz"
    with gzip.open(path, "rt") as stream:
        cases = list(map(json.loads, stream))
    frozen = json.loads((HERE / "inference-lock.json").read_bytes())
    assert [c["job"] for c in cases] == frozen["jobs"] and len(cases) == 64
    assert (
        frozen["inputs"]["coefficients"]
        == hashlib.sha256((MODEL / "coefficients.json").read_bytes()).hexdigest()
    )
    assert frozen["inputs"]["scoring"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    constant = np.asarray(json.loads((MODEL / "coefficients.json").read_bytes())["intercepts"])
    stats = np.zeros((len(cases), 2, 4))
    groups = {"veto": [], "send": []}
    records = []
    refusals = refusals_different_winner = 0
    for i, case in enumerate(cases):
        assert sum(r["sampling_weight"] for r in case["roots"]) == sum(
            case["eligible_counts"].values()
        )
        for r in case["roots"]:
            actor = case["seat"]
            offer = TradeOffer(
                "audit",
                actor,
                r["offer"]["recipient"],
                tuple(r["offer"]["give"]),
                tuple(r["offer"]["receive"]),
            )
            view = view_from_dict(r["view"])
            assert view.player_id == actor and view.context.turn_number == r["turn"]
            recomputed = pass_model.features(view, offer)
            np.testing.assert_allclose(recomputed, r["features"], rtol=1e-12, atol=1e-12)
            prediction = pass_model.predict_features(recomputed)
            veto = bool(pass_model.veto(prediction))
            assert veto == bool(pass_model.should_pass(view, offer))
            assert [t["seed"] for t in r["tapes"]] == case["job"]["future_tapes"] and len(
                r["tapes"]
            ) == 2
            wins = [
                [
                    int(t["send"]["winner"] == p) - int(t["pass"]["winner"] == p)
                    for p in (actor, offer.recipient)
                ]
                for t in r["tapes"]
            ]
            for t in r["tapes"]:
                if not t["send"]["accepted"]:
                    refusals += 1
                    refusals_different_winner += t["send"]["winner"] != t["pass"]["winner"]
            delta = np.mean(wins, axis=0)
            weight = r["sampling_weight"]
            assert weight == case["eligible_counts"][r["stratum"]] and weight > 0
            stats[i, :, 0] += weight
            stats[i, :, 1] += weight * veto
            stats[i, :, 2] += weight * delta
            stats[i, :, 3] += weight * veto * delta
            record = dict(
                board=case["board"],
                seat=actor,
                turn=r["turn"],
                weight=weight,
                veto=veto,
                accepted=r["tapes"][0]["send"]["accepted"],
                stratum=r["stratum"],
                predicted=prediction.tolist(),
                observed=delta.tolist(),
                offer=r["offer"],
            )
            groups["veto" if veto else "send"].append(record)
            records.append(record)

    totals = stats.sum(axis=0)
    point = estimates(totals)
    rng = np.random.default_rng(199108934)
    draws = rng.integers(0, len(cases), size=(20000, len(cases)))
    boot = estimates(stats[draws].sum(axis=1))
    ci = np.quantile(boot, [0.025, 0.975], axis=0)
    comparisons = {}
    for p, name in enumerate(("proposer", "recipient")):
        comparisons[name] = {
            ref: dict(difference=float(point[p, j]), whole_board_ci95=ci[:, p, j].tolist())
            for j, ref in enumerate(("gate_minus_send", "gate_minus_pass", "gate_minus_random"))
        }
    diagnostics = {}
    for group, recs in {**groups, "all": records}.items():
        weights = [r["weight"] for r in recs]
        info = dict(roots=len(recs), weighted_opportunities=sum(weights))
        if recs:
            predicted, observed = (
                np.asarray([r[k] for r in recs]) for k in ("predicted", "observed")
            )
            for key, values in (
                ("mean_predicted", predicted),
                ("mean_observed", observed),
                ("mse", (predicted - observed) ** 2),
                ("constant_mse", (constant - observed) ** 2),
            ):
                info[key] = np.average(values, weights=weights, axis=0).tolist()
        diagnostics[group] = info
    out = dict(
        boards=len(cases),
        boards_with_offers=sum(bool(c["roots"]) for c in cases),
        roots=len(records),
        paired_futures=2 * len(records),
        terminal_games=4 * len(records),
        declined_futures=refusals,
        declined_different_winner=refusals_different_winner,
        weighted_veto_rate=float(totals[0, 1] / totals[0, 0]),
        diagnostics=diagnostics,
        contrasts=comparisons,
        cases_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    (HERE / "summary.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    (HERE / "predictions.jsonl.gz").write_bytes(
        gzip.compress(
            b"".join(
                json.dumps(r, separators=(",", ":"), allow_nan=False).encode() + b"\n"
                for r in records
            ),
            mtime=0,
        )
    )
    print(out["diagnostics"], out["contrasts"]["proposer"])


if __name__ == "__main__":
    summarize()
