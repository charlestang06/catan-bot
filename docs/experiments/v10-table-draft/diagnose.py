"""Compare frozen public setup forecasts to observed V9 placements. Stops before regular play."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
import torch

from colonist_rl.greedy_no_trade import GreedyNoTrade
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner.human_opponent import HumanTournamentPolicy
from colonist_rl.planner.opening_position_value import setup_stage
from colonist_rl.planner.v9_discard_policy import DiscardValuePolicy
from colonist_rl.planner.v10_table_draft import _project, choose_table_draft
from colonist_rl.simulator import corrected_game


def main():
    torch.set_num_threads(1)
    parser = argparse.ArgumentParser()
    parser.add_argument("--field", choices=["strong", "mixed", "human-style"], default="strong")
    field = parser.parse_args().field
    metrics = {"pinned_neural": Counter(), "greedy_pips": Counter()}
    changes = Counter()
    timings = []
    start = {"strong": 740395101, "mixed": 740395121, "human-style": 740395141}[field]
    boards = list(range(start, start + 12))
    for ordinal, seed in enumerate(boards):
        # Rotate which physical seat is focal, with the opposition arranged clockwise.
        focal = ordinal % 4
        stocks = [DiscardValuePolicy() for _ in range(4)]
        if field == "mixed":
            stocks[(focal + 2) % 4] = HeuristicPolicy(seed + (focal + 2) % 4)
            stocks[(focal + 3) % 4] = GreedyNoTrade()
        if field == "human-style":
            stocks[(focal + 1) % 4] = HumanTournamentPolicy(return_survival=True)
        game = corrected_game()
        view = game.reset(seed)
        menus = []
        for _ in range(16):
            actor = stocks[view.player_id]
            action = (
                actor.select_action(view) if isinstance(actor, GreedyNoTrade) else actor.act(view)
            )
            if setup_stage(view):
                menus.append((view, action))
            view = game.step(action).observation
        actual = [(view.player_id, action.target) for view, action in menus]
        for index, (view, action) in enumerate(menus):
            for algorithm, counts in metrics.items():
                forecast = _project(view, action, use_neural=algorithm == "pinned_neural")[2]
                assert [seat for seat, _ in forecast] == [seat for seat, _ in actual[index:]]
                for ahead, (pred, observed) in enumerate(
                    zip(forecast[1:], actual[index + 1 :], strict=True), start=1
                ):
                    counts["future_placements"] += 1
                    counts["future_placements_exact"] += pred == observed
                    if ahead == 1:
                        counts["next_placements"] += 1
                        counts["next_placements_exact"] += pred == observed
                    if index < 4 and observed[0] == view.player_id:
                        counts["own_return_placements"] += 1
                        counts["own_return_placements_exact"] += pred == observed
            if field != "strong" and view.player_id != focal:
                continue
            when = perf_counter()
            pick = choose_table_draft(view, action)
            timings.append((perf_counter() - when) * 1000)
            stage = str(setup_stage(view))
            changes["menus_stage_" + stage] += 1
            changes["changed_stage_" + stage] += pick is not action
    report = {
        "seeds": boards,
        "rules": "corrected_game, 16 setup actions per board; four pinned V9s"
        if field == "strong"
        else f"corrected_game, 16 setup actions per board, {field} opponents, focal seat rotating. Forecast on every menu; policy changes for focal only.",
        "forecast": metrics,
        "changes": changes,
        "added_setup_decision_ms": {
            "p50": round(float(np.median(timings)), 1),
            "p95": round(float(np.quantile(timings, 0.95)), 1),
        },
    }
    path = Path(__file__).parent / ("results.json" if field == "strong" else field + ".json")
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(path.read_text())


if __name__ == "__main__":
    main()
