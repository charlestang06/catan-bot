"""Pair every held-out release game with a complete online challenger game."""

from concurrent.futures import ProcessPoolExecutor

import candidate
import collect
import forecast
import numpy as np


def first_eligible(control, model):
    for site in control["sites"]:
        p = forecast.estimate(site["features"], model)
        if site["alternative"] is not None and p <= 0.65:
            return site, p
    return None


def eligibility_counts(controls, model):
    pairs = [
        (forecast.estimate(s["features"], model), s["alternative"])
        for g in controls
        for s in g["sites"]
    ]
    alternatives = [p for p, a in pairs if a is not None]
    return {
        "all_sites": len(pairs),
        "low_forecast": sum(p <= 0.65 for p, _ in pairs),
        "unprotected_concrete_alternative": len(alternatives),
        "minimum_forecast_with_alternative": min(alternatives, default=None),
    }


def main():
    controls = forecast.load("heldout")
    assert [g["board"] for g in controls] == list(range(932418000, 932418096))
    model = collect.json.loads((forecast.HERE / "model.json").read_text())
    exposures, diffs, full_games = [], [], []
    with (
        collect._single_thread_environment(),
        ProcessPoolExecutor(max_workers=2, initializer=collect._configure_worker) as pool,
    ):
        for base, treatment in zip(
            controls, pool.map(candidate.play_on_board, [g["board"] for g in controls]), strict=True
        ):
            assert base["board"] == treatment["board"] and base["seat"] == treatment["seat"]
            seat, eligible = base["seat"], first_eligible(base, model)
            full_games.append(treatment)
            change = treatment["intervention"]
            if eligible is None:
                assert (
                    change is None
                    and base["scores"] == treatment["scores"]
                    and base["winner"] == treatment["winner"]
                )
            else:
                site, p = eligible
                assert site["observation"] == change["observation"] and p == change["forecast"]
                assert (
                    site["alternative"] == change["alternative"] and site["site"] == change["site"]
                )
                exposures.append(
                    {
                        "board": base["board"],
                        "seat": seat,
                        "table": base["table"],
                        "control_score": base["scores"][seat],
                        "control_win": base["winner"] == seat,
                        "control_site_outcome": site["outcome"],
                        "forecast": p,
                        "site": site["site"],
                        "turn": site["turn"],
                        "alternative": site["alternative"],
                        "challenger_score": treatment["scores"][seat],
                        "challenger_win": treatment["winner"] == seat,
                        "challenger_scores": treatment["scores"],
                        "decision": change,
                    }
                )
            diffs.append(int(treatment["winner"] == seat) - int(base["winner"] == seat))
    controls_won = sum(g["winner"] == g["seat"] for g in controls)
    diffs = np.asarray(diffs)
    rng = np.random.default_rng(4021751)
    delta = rng.choice(diffs, size=(20000, len(diffs))).mean(axis=1)
    forecast.write(
        "intervention.json",
        {
            "boards": len(diffs),
            "full_challenger_games": len(full_games),
            "eligibility": eligibility_counts(controls, model),
            "changed": len(exposures),
            "control_wins": controls_won,
            "challenger_wins": int(controls_won + diffs.sum()),
            "gained": int((diffs == 1).sum()),
            "lost": int((diffs == -1).sum()),
            "paired_difference_95": np.quantile(delta, [0.025, 0.975]).tolist(),
            "cases": exposures,
            "complete_games": full_games,
        },
    )


if __name__ == "__main__":
    main()
