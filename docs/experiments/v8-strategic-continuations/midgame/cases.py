"""Replay concrete paired flips and inspect the purchases after the initial choice."""

import argparse
import gzip
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

from study import ARENA, HERE, one

from tools.fast_paired_study import _configure_worker, _single_thread_environment

TAPE = ARENA["ChanceTape"]


def game(slot, arm, root, expected):
    records = []
    valuations = []
    road_changes = []
    initial = root["version"]
    last = root["turn"] + 12
    keys = (
        "BUILD_CITY",
        "BUILD_SETTLEMENT",
        "BUILD_ROAD",
        "BUY_DEVELOPMENT_CARD",
        "PLAY_KNIGHT_CARD",
        "PLAY_MONOPOLY",
        "PLAY_ROAD_BUILDING",
        "PLAY_YEAR_OF_PLENTY",
        "MARITIME_TRADE",
        "END_TURN",
    )

    class Trace(TAPE):
        def step(self, driver, view, action):
            result = super().step(driver, view, action)
            if initial <= view.context.version:

                def holder(snapshot):
                    return next((p.player_id for p in snapshot.players if p.has_longest_road), None)

                before, after = holder(view), holder(result.observation)
                if before != after:
                    road_changes.append(
                        {
                            "turn": view.context.turn_number,
                            "from": before,
                            "to": after,
                            "actor": view.player_id,
                            "action": action.kind,
                            "target": action.target,
                        }
                    )
            if initial <= view.context.version and view.context.turn_number <= last:
                if view.player_id == slot["seat"] and action.kind in keys:
                    score = driver.env.observe(slot["seat"]).own_victory_points
                    records.append(
                        {
                            "turn": view.context.turn_number,
                            "action": action.kind,
                            "target": action.target,
                            "own_after": score,
                        }
                    )
                if (
                    view.context.turn_owner == slot["seat"] and action.kind == "END_TURN"
                ) or result.terminated:
                    valuations.append(
                        [
                            view.context.turn_number,
                            driver.env.observe(slot["seat"]).own_victory_points,
                        ]
                    )
            return result

    with patch.dict(ARENA["run_game"].__globals__, {"ChanceTape": Trace}):
        actual, _ = one(slot, arm)
    assert actual["trace"] == expected["trace"] and actual["winner"] == expected["winner"]
    steps = list(root["steps"])
    for record in records:
        if steps and [record["action"], record["target"]] == steps[0]:
            steps.pop(0)
    return {
        "winner": actual["winner"],
        "terminal_score": actual["points"][slot["seat"]],
        "terminal_turn": actual["turn"],
        "point_boundaries": valuations,
        "road_award_changes_through_terminal": road_changes,
        "remaining_exact_steps_in_original_order": steps,
        "first_actions": records,
    }


def inspect(task):
    row, arm = task
    slot = {k: row[k] for k in ("board", "seat", "field", "layout", "chance")}
    root = row[arm]["root"]
    return {
        **slot,
        "arm": arm,
        "root": root,
        "stock": game(slot, "stock", root, row["stock"]),
        "candidate": game(slot, arm, root, row[arm]),
    }


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=("run", "check"))
    opts = cli.parse_args()
    rows = list(
        map(json.loads, gzip.decompress((HERE / "screen-games.jsonl.gz").read_bytes()).splitlines())
    )
    tasks = []
    for arm in ("single", "follow"):
        selected = Counter()
        for row in rows:
            if not row[arm]["root"]:
                continue
            a = row["stock"]["winner"] == row["seat"]
            b = row[arm]["winner"] == row["seat"]
            key = "gained" if b and not a else "lost" if a and not b else "stable"
            if selected[key] == 0:
                selected[key] += 1
                tasks.append((row, arm))
    with (
        _single_thread_environment(),
        ProcessPoolExecutor(2, initializer=_configure_worker) as pool,
    ):
        output = list(pool.map(inspect, tasks))
    text = json.dumps(output, indent=2) + "\n"
    target = HERE / "cases.json"
    if opts.mode == "run":
        target.write_text(text)
    else:
        assert text == target.read_text()
    print("Verified", len(output), "matched complete-game examples.")


if __name__ == "__main__":
    main()
