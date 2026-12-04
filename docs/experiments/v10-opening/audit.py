"""Audit second-settlement choices on public positions reached by pinned V9."""

import json
from collections import Counter
from time import perf_counter

import numpy as np
import torch

from colonist_rl.consequences import PUBLIC_BUILD_COSTS
from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.road_plan_value import board_production, maritime_ratios
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_opening import choose_opening_action
from colonist_rl.simulator import corrected_game


def main():
    torch.set_num_threads(1)
    rolls = np.random.default_rng(5819037).integers(1, 7, (2, 128, 16)).sum(axis=0)
    changes = Counter()
    seat_changes = Counter()
    samples = Counter()
    ranks = ("v9", "economy", "market")
    stats = {name: [] for name in ranks}
    timing = {name: [] for name in ranks[1:]}
    boards = range(845061300, 845061324)
    for seed in boards:
        game = corrected_game()
        view = game.reset(seed)
        agents = [DiscardValuePolicy() for _ in range(4)]
        for _ in range(16):
            incumbent = agents[view.player_id].act(view)
            if setup_stage(view) == 2:
                actions = {"v9": incumbent}
                for mode in ranks[1:]:
                    start = perf_counter()
                    actions[mode] = choose_opening_action(view, incumbent, mode)
                    timing[mode].append(1000 * (perf_counter() - start))
                for a, b in (("economy", "v9"), ("market", "v9"), ("market", "economy")):
                    changes[f"{a}_vs_{b}"] += actions[a] != actions[b]
                samples[view.player_id] += 1
                seat_changes[view.player_id] += actions["market"] != actions["economy"]
                layout = board_production(view.board)
                home = next(b.vertex for b in view.buildings if b.owner == view.player_id)
                for name, action in actions.items():
                    site = action.target
                    income = layout.by_site_and_roll[home] + layout.by_site_and_roll[site]
                    hand = income[rolls].sum(axis=1) + layout.by_site_and_roll[site].sum(axis=0)
                    hand += view.hand
                    balance = hand - PUBLIC_BUILD_COSTS["BUILD_CITY"]
                    rates = maritime_ratios(layout.ports, (home, site))
                    available = (np.maximum(0, balance) // rates).sum(axis=1)
                    missing = np.maximum(0, -balance).sum(axis=1)
                    stats[name].append((
                        (layout.pips[home] + layout.pips[site]).sum(),
                        (available >= missing).mean(),
                    ))
            game.step(incumbent)
            view = game.observe()
    result = {
        "board_first": boards.start,
        "board_last": boards.stop - 1,
        "menus": sum(samples.values()),
        "changed_menus": changes,
        "market_vs_economy_changes_by_player_id": seat_changes,
        "forecast": {
            name: dict(zip(
                ("gross_pips_per_36_rolls", "solo_city_affordable_after_16_rolls"),
                np.mean(values, axis=0).round(5),
            ))
            for name, values in stats.items()
        },
        "incremental_mean_ms": {k: round(float(np.mean(v)), 2) for k, v in timing.items()},
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
