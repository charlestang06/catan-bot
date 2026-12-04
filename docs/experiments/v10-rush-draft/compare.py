"""Compare frozen settlement choices on identical observed stock V9 public menus."""

import json
from collections import Counter
from time import perf_counter

import numpy as np
import torch

from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_rush_draft import choose_rush_draft
from colonist_rl.planner.v10_strength_open import choose_strength_open
from colonist_rl.planner.v10_table_draft import choose_table_draft
from colonist_rl.simulator import corrected_game


def main():
    torch.set_num_threads(1)
    counts = Counter()
    trace = []
    durations = []
    seeds = list(range(740395171, 740395179))
    for seed in seeds:
        game = corrected_game()
        view = game.reset(seed)
        stocks = [DiscardValuePolicy() for _ in range(4)]
        for _ in range(16):
            incumbent = stocks[view.player_id].act(view)
            stage = setup_stage(view)
            if stage:
                start = perf_counter()
                rush = choose_rush_draft(view, incumbent)
                durations.append((perf_counter() - start) * 1000)
                candidates = {
                    "v9": incumbent,
                    "recipe": choose_strength_open(view, incumbent, "recipe"),
                    "table": choose_table_draft(view, incumbent),
                }
                counts[f"menus_stage_{stage}"] += 1
                for name, action in candidates.items():
                    counts[f"rush_differs_{name}_stage_{stage}"] += action != rush
                trace.append(
                    {
                        "seed": seed,
                        "seat": view.player_id,
                        "stage": stage,
                        "rush": rush.target,
                        **{k: v.target for k, v in candidates.items()},
                    }
                )
            view = game.step(incumbent).observation
    report = {
        "seeds": seeds,
        "counts": counts,
        "rush_added_setup_ms": {
            "p50": round(float(np.median(durations)), 1),
            "p95": round(float(np.quantile(durations, 0.95)), 1),
        },
        "picks": trace,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
