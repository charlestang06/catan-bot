"""Secondary same-price control defined from the fitting set before scoring validation.

Choose using the share of compatible hands that can pay without losing recipe
utility, with the exact same ten-point switching margin as the fitted model.
"""

import json
from pathlib import Path
import numpy as np
from fit import read, sha
from policy import probabilities, select

HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    coefficient = json.loads((HERE / "coefficients.json").read_bytes())
    stats = {}
    for panel in ("fit", "validation"):
        counts = np.zeros((len(read(panel)), 5), int)
        for board, b in enumerate(read(panel)):
            for origin in b["origins"]:
                rows = origin["rows"]
                original = [r["recipient"] for r in rows].index(origin["original"][0])
                x = np.array([r["features"] for r in rows])
                fitted = select(original, probabilities(x, coefficient))
                simple = select(original, x[:, 2])
                counts[board] += [
                    1,
                    int(rows[fitted]["accepted"]),
                    int(rows[simple]["accepted"]),
                    int(rows[original]["accepted"]),
                    int(simple != fitted),
                ]
        samples = np.random.default_rng(199205994).integers(len(counts), size=(20000, len(counts)))
        counts_draws = counts[samples].sum(axis=1)
        nonempty = counts_draws[:, 0] > 0
        diff = (counts_draws[nonempty, 1] - counts_draws[nonempty, 2]) / counts_draws[nonempty, 0]
        origins, fit, simple, native, different = map(int, counts.sum(axis=0))
        stats[panel] = dict(
            boards=len(counts),
            origins=origins,
            fitted_accepted=fit,
            simple_accepted=simple,
            learned_accepted=native,
            different_partner=different,
            fitted_minus_simple=(fit - simple) / origins,
            board_ci95=np.quantile(diff, [0.025, 0.975]).tolist(),
        )
    stats["coefficients_sha256"] = sha(HERE / "coefficients.json")
    (HERE / "recipe-control.json").write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n")
    print(stats)
