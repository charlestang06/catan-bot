"""Reconstruct every held-out decision with release playing and the shipped arrival estimator."""

import hashlib
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import collect
import forecast
import numpy as np

SOURCE = Path(__file__).resolve().parents[4] / "src/colonist_rl/planner/settlement_arrival.py"


def estimator():
    name = "colonist_rl.planner.settlement_arrival"
    spec = importlib.util.spec_from_file_location(name, SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def replay(game):
    if not game["sites"]:
        return []
    module = estimator()
    model = json.loads((forecast.HERE / "model.json").read_text())
    expected = {s["version"]: s for s in game["sites"]}
    seen, rows = set(), []
    driver, actor, tape, seat, _ = collect.fresh(game["board"])
    for _ in range(5000):
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        focal = view.player_id == seat
        action = actor.act(view) if focal else driver.opponent_action()
        target, route = actor.destination_plan.target, actor.destination_plan.route
        if focal and collect.nominated(view, action, target, route, seen):
            site = expected.pop(view.context.version)
            assert site["site"] == target and site["route"] == list(route)
            with patch.object(module, "_ordered_arrival", wraps=module._ordered_arrival) as ordered:
                estimate = module.forecast_settlement_arrival(
                    view, action, site=target, route=route, previous_sites=seen
                )
            seen.add(target)
            if estimate is None:
                rows.append({"board": game["board"], "site": target, "excluded": True})
            else:
                oracle = [forecast.estimate(site["features"], model, h) for h in (2, 11)]
                assert list(ordered.call_args.args[2:]) == oracle
                final = [estimate.by_two_own_turns, estimate.by_eleven_own_turns]
                nested = oracle if oracle[0] <= oracle[1] else [sum(oracle) / 2] * 2
                assert final == nested
                rows.append(
                    {
                        "board": game["board"],
                        "site": target,
                        "raw": oracle,
                        "package": final,
                        "observed": [
                            site["own_turns"] is not None and site["own_turns"] <= h
                            for h in (2, 11)
                        ],
                    }
                )
            if not expected:
                break
        result = tape.step(driver, view, collect._action(view, action))
        assert not result.terminated and not result.truncated
    assert not expected
    return rows


def main():
    games = forecast.load("heldout")
    assert len(games) == 96
    with (
        collect._single_thread_environment(),
        ProcessPoolExecutor(max_workers=2, initializer=collect._configure_worker) as pool,
    ):
        cases = [row for group in pool.map(replay, games) for row in group]
    supported = [r for r in cases if not r.get("excluded")]
    assert len(cases) == sum(len(g["sites"]) for g in games)
    metrics = {}
    p = np.array([r["package"] for r in supported])
    y = np.array([r["observed"] for r in supported], dtype=float)
    for i, h in enumerate((2, 11)):
        prob = p[:, i]
        obs = y[:, i]
        clip = np.clip(prob, 0.01, 0.99)
        metrics[str(h)] = {
            "observed": float(obs.mean()),
            "mean_p": float(prob.mean()),
            "brier": float(np.mean((prob - obs) ** 2)),
            "log_loss": float(-np.mean(obs * np.log(clip) + (1 - obs) * np.log1p(-clip))),
        }
    forecast.write(
        "package-parity.json",
        {
            "release": "e57c8ffc38b731d4685032e67fa937e648ddb8ba",
            "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "boards": len(games),
            "nominations": len(cases),
            "exact_raw_pairs": len(supported),
            "supported": len(supported),
            "excluded": [r for r in cases if r.get("excluded")],
            "pooled": [r for r in supported if r["raw"] != r["package"]],
            "package_metrics": metrics,
        },
    )


if __name__ == "__main__":
    main()
