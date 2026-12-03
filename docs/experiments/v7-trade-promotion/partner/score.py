"""Evaluate every fixed-price recipient choice and whole-board paired intervals."""

import json
from pathlib import Path

import numpy as np

from fit import HERE, read, sha
from policy import probabilities, select


def summary(panel):
    model = json.loads((HERE / "coefficients.json").read_bytes())
    checked = read(panel)
    if panel == "validation":
        assert [b["board"] for b in checked] == list(range(199205048, 199205064))
    board_counts = []
    calibration = {
        name: np.zeros((5, 3))
        for name in ("model", "available_card", "recipe_share", "training_rate", "payer_share")
    }
    sample = None
    first_affected = None
    for case in checked:
        counts = dict(
            origins=0,
            rows=0,
            learned=0,
            partner=0,
            availability=0,
            oracle=0,
            changes=0,
            improved=0,
            worsened=0,
        )
        for check in case["origins"]:
            rows = check["rows"]
            counts["rows"] += len(rows)
            counts["origins"] += 1
            l = next(i for i, r in enumerate(rows) if r["recipient"] == check["original"][0])
            x = np.array([r["features"] for r in rows])
            y = np.asarray([r["accepted"] for r in rows], dtype=float)
            p = probabilities(x, model)
            chosen = select(l, p)
            # Retain the learned partner on availability ties, otherwise choose
            # the earliest clockwise maximizer under the same eligible menu.
            a = l if x[l, 0] == np.max(x[:, 0]) else int(np.argmax(x[:, 0]))
            scores = {
                "model": p,
                "available_card": x[:, 0],
                "recipe_share": x[:, 2],
                "training_rate": np.full(len(rows), model["train_frequency"]),
                "payer_share": x[:, 1],
            }
            for name, prob in scores.items():
                err = (prob - y) ** 2
                counts["brier_" + name] = counts.get("brier_" + name, 0) + float(err.mean())
                counts["log_loss_" + name] = counts.get("log_loss_" + name, 0) - float(
                    np.mean(
                        y * np.log(np.clip(prob, 1e-8, 1 - 1e-8))
                        + (1 - y) * np.log(np.clip(1 - prob, 1e-8, 1 - 1e-8))
                    )
                )
                for actual, estim in zip(y, prob, strict=True):
                    band = min(4, int(estim * 5))
                    calibration[name][band] += np.array([1, estim, actual]) / len(rows)
            counts["partner"] += int(y[chosen])
            counts["learned"] += int(y[l])
            counts["availability"] += int(y[a])
            counts["oracle"] += int(max(y))
            counts["changes"] += int(chosen != l)
            counts["improved"] += int(y[chosen] > y[l])
            counts["worsened"] += int(y[chosen] < y[l])
            if chosen != l and (sample is None or (first_affected is None and y[chosen] != y[l])):
                example = dict(
                    board=case["board"],
                    seat=case["slot"]["seat"],
                    turn=check["turn"],
                    original=check["original"],
                    selected=rows[chosen]["recipient"],
                    p_l=float(p[l]),
                    p_d=float(p[chosen]),
                    original_reply=bool(y[l]),
                    selected_reply=bool(y[chosen]),
                )
                if sample is None:
                    sample = example
                if y[chosen] != y[l] and first_affected is None:
                    first_affected = example
        board_counts.append(counts)
    keys = sorted(set.union(*(set(d) for d in board_counts)))
    cols = {k: np.array([c.get(k, 0) for c in board_counts]) for k in keys}
    n = float(cols["origins"].sum())
    metrics = {k: float(cols[k].sum() / n) for k in keys if k not in ("origins", "rows")}
    groups = {
        name: sum(int(r[key]) for r in board_counts)
        for name, key in (
            ("accepted_learned", "learned"),
            ("accepted_model", "partner"),
            ("accepted_availability", "availability"),
            ("choices_changed", "changes"),
            ("gained", "improved"),
            ("lost", "worsened"),
            ("oracle_accepts", "oracle"),
        )
    }
    draws = np.random.default_rng(199205992).integers(len(checked), size=(20000, len(checked)))
    denom = cols["origins"][draws].sum(axis=1)

    def contrast(a, b):
        byboard = cols[a] - cols[b]
        boots = (byboard[draws].sum(axis=1)[denom > 0]) / denom[denom > 0]
        return dict(
            difference=float(byboard.sum() / n),
            paired_board_ci95=np.percentile(boots, [2.5, 97.5]).tolist(),
        )

    effects = {
        a + "_minus_" + b: contrast(a, b)
        for a, b in (
            ("partner", "learned"),
            ("partner", "availability"),
            ("brier_model", "brier_training_rate"),
            ("brier_model", "brier_available_card"),
            ("brier_model", "brier_recipe_share"),
        )
    }
    calibration = {
        name: [
            dict(
                interval=[i / 5, (i + 1) / 5],
                weight=float(weight),
                mean_predicted=float(pred / weight) if weight else None,
                mean_accepted=float(y / weight) if weight else None,
            )
            for i, (weight, pred, y) in enumerate(bins)
        ]
        for name, bins in calibration.items()
    }
    return dict(
        panel=panel,
        boards=len(checked),
        origins=int(n),
        safe_rows=int(cols["rows"].sum()),
        source_sha256=sha(HERE / (panel + ".jsonl.gz")),
        coefficient_sha256=sha(HERE / "coefficients.json"),
        metrics=metrics,
        totals=groups,
        contrasts=effects,
        calibration=calibration,
        first_changed=sample,
        first_changed_response=first_affected,
        advance=bool(
            effects["partner_minus_learned"]["difference"] >= 0.05
            and metrics["brier_model"] < metrics["brier_training_rate"]
        ),
    )


if __name__ == "__main__":
    for panel in ("fit", "validation"):
        result = summary(panel)
        output = json.dumps(result, indent=2, sort_keys=True) + "\n"
        (HERE / (panel + "-results.json")).write_text(output)
        print(
            panel,
            result["origins"],
            result["safe_rows"],
            result["totals"],
            result["metrics"]["brier_model"],
            result["metrics"]["brier_training_rate"],
            result["advance"],
            flush=True,
        )
