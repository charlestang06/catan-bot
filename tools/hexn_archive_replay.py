"""Replay published HexN games action by action with the pinned HexSet engine."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from tools.hexn_audit import SOURCE, cached_file
from tools.hexn_upstream import PINS, source_trees

PAPER_ENGINE = "8b9979fd14e18cd1d71ab1116ac0b55802c29878"


def replay_release(cache, engine, commit, boards):
    sys.path.insert(0, str(engine))
    from hexset.gym.driver import seat_points
    from hexset.record import ReplayError, from_json, replay

    manifest = json.loads(SOURCE.read_text())
    ladder = cached_file(cache, "ladder/ladder-block.jsonl", manifest, fetch=False)
    actions = awarded = wins = games = hidden = 0
    with ladder.open() as stream:
        for line in stream:
            row = json.loads(line)
            game = replay(from_json(line))
            # Resigned games may end below the victory target. The award is external
            # to the rules engine; retain and verify that result as recorded.
            if (game.won_by is None) != (row["awarded"] is not None):
                raise ValueError(f"Terminal winner and recorded award disagree in game {games}")
            winner = row["awarded"] if game.won_by is None else game.won_by
            won = row["entrants"][winner] == "HexN-Ensemble"
            if won != row["result"]["won"]:
                raise ValueError(f"Unexpected ladder result in game {games}")
            actions += len(row["actions"])
            games += 1
            awarded += game.won_by is None
            hidden += bool(row["hidden"])
            wins += won

    cells = {}
    for cell in ("fig3-none-vs-catanrl", "fig3-setup-vs-catanrl"):
        path = cached_file(cache, f"eval/{cell}.jsonl.zst", manifest, fetch=False)
        lines = subprocess.check_output(["zstd", "-dc", str(path)]).splitlines()
        header = json.loads(lines[0])
        required = set(range(2 * boards))
        if len(required) > header["games"]:
            raise ValueError(f"{cell} contains only {header['games'] // 2} board pairs")
        steps = 0
        failures = []
        for line in lines[1:]:
            row = json.loads(line)
            if row["index"] not in required:
                continue
            if row["board_index"] != row["index"] // 2:
                raise ValueError("Unexpected board index")
            try:
                game = replay(from_json(json.dumps(row["record"])))
                points = seat_points(game)
                if row["points"] != [points[s] for s in row["seating"]]:
                    raise ValueError("Terminal score disagreement")
                if game.won_by != row["seat"]:
                    raise ValueError("Winner disagreement")
            except (ReplayError, ValueError) as error:
                failures.append({"index": row["index"], "error": str(error)})
            else:
                steps += len(row["record"]["actions"])
            required.remove(row["index"])
            if not required:
                break
        if required:
            raise ValueError(f"Missing evaluation games {sorted(required)} in {cell}")
        cells[cell] = {
            "attempted_games": boards * 2,
            "verified_games": boards * 2 - len(failures),
            "actions_in_verified_games": steps,
            "failures": sorted(failures, key=lambda failure: failure["index"]),
        }

    return {
        "dataset_revision": manifest["revision"],
        "engine_commit": commit,
        "ladder": {
            "games": games,
            "legal_actions_replayed": actions,
            "hexn_wins": wins,
            "board_finishes": games - awarded,
            "awarded_after_final_action": awarded,
            "games_with_masked_cards": hidden,
        },
        "agent_board_indices": list(range(boards)),
        "agent_cells": cells,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    engines = parser.add_mutually_exclusive_group(required=True)
    engines.add_argument("--sources", type=Path, help="pinned upstream training source cache")
    engines.add_argument(
        "--paper-engine", type=Path, help="clean checkout of paper-date HexSet 1.33.0"
    )
    parser.add_argument(
        "--cache", type=Path, required=True, help="published game cache from hexn_audit"
    )
    parser.add_argument(
        "--boards", type=int, default=8, help="first N seat-swapped boards per evaluation cell"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not (1 <= args.boards <= 2000):
        parser.error("--boards must be between 1 and 2000")
    if args.paper_engine:
        engine, commit = args.paper_engine.resolve(), PAPER_ENGINE
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=engine, text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=engine, text=True)
        if head != commit or dirty:
            parser.error(f"--paper-engine must be a clean checkout of {commit}")
    else:
        sources = args.sources.resolve()
        source_trees(sources, fetch=False)
        engine, commit = sources / "HexSet", PINS["HexSet"]
    result = replay_release(args.cache, engine, commit, args.boards)
    args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
