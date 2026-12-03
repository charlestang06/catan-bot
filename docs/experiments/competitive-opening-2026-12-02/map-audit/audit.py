"""Compare a manual token transcription with the public view of 128 fresh boards."""

from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path
from statistics import mean, median

from colonist_rl.contracts import RESOURCES
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.simulator import FourPlayerGame


ROOT = Path(__file__).resolve().parent
SEEDS = range(198762000, 198762128)
TILE_COUNTS = {"WOOD": 4, "BRICK": 3, "SHEEP": 4, "WHEAT": 4, "ORE": 3}
TOKENS = Counter([2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12])


def resource_totals(numbers):
    counts = {resource: len(tokens) for resource, tokens in numbers.items()}
    all_tokens = Counter(number for tokens in numbers.values() for number in tokens)
    if counts != TILE_COUNTS or all_tokens != TOKENS:
        raise ValueError(f"Nonstandard tiles or tokens: {numbers}")
    return {
        resource: sum(6 - abs(7 - number) for number in numbers[resource])
        for resource in RESOURCES
    }


def describe(rows):
    stats = {}
    for resource in RESOURCES:
        values = [row["pips"][resource] for row in rows]
        stats[resource] = {
            "min": min(values), "mean": mean(values),
            "median": median(values), "max": max(values),
        }
    return stats


def equally_narrow_subsets(rows, size, wheat_span, ore_span):
    """Count equally sized subsets whose two resource spans are at most these limits."""
    pairs = [(row["pips"]["WHEAT"], row["pips"]["ORE"]) for row in rows]
    count = 0
    for wheat_min in {wheat for wheat, _ in pairs}:
        for ore_min in {ore for _, ore in pairs}:
            in_window = [
                (wheat, ore) for wheat, ore in pairs
                if wheat_min <= wheat <= wheat_min + wheat_span
                and ore_min <= ore <= ore_min + ore_span
            ]
            # Count each subset exactly once, at its actual two minima. A single
            # board need not have both minima. Use inclusion-exclusion for ties.
            count += (
                comb(len(in_window), size)
                - comb(sum(w > wheat_min for w, _ in in_window), size)
                - comb(sum(o > ore_min for _, o in in_window), size)
                + comb(sum(w > wheat_min and o > ore_min for w, o in in_window), size)
            )
    return count


def main():
    source_path = ROOT / "official-layouts.json"
    source = json.loads(source_path.read_text())
    tournament = [
        {"round": board["round"], "pips": resource_totals(board["numbers"])}
        for board in source["boards"]
    ]
    env = FourPlayerGame(corrected_topology=True)
    simulation = []
    for seed in SEEDS:
        tiles = env.reset(seed=seed).board.tiles
        if sum(tile.resource == "DESERT" and tile.number == 0 for tile in tiles) != 1:
            raise ValueError(f"Unexpected desert at seed {seed}")
        numbers = {
            resource: [tile.number for tile in tiles if tile.resource == resource]
            for resource in RESOURCES
        }
        simulation.append({"seed": seed, "pips": resource_totals(numbers)})

    official_stats = describe(tournament)
    coverage = {}
    seen_together = set(range(len(simulation)))
    for resource in ["WHEAT", "ORE"]:
        lo = official_stats[resource]["min"]
        hi = official_stats[resource]["max"]
        values = [row["pips"][resource] for row in simulation]
        within = {i for i, value in enumerate(values) if lo <= value <= hi}
        seen_together &= within
        coverage[resource] = {
            "tournament_range_inclusive": [lo, hi],
            "sim_below": sum(value < lo for value in values),
            "sim_within": len(within),
            "sim_above": sum(value > hi for value in values),
        }
    spans = {r: official_stats[r]["max"] - official_stats[r]["min"] for r in ["WHEAT", "ORE"]}
    subset_size = len(tournament)
    count = equally_narrow_subsets(simulation, subset_size, spans["WHEAT"], spans["ORE"])
    total = comb(len(simulation), subset_size)
    result = {
        "source": source["source"],
        "input_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "engine": verify_engine_installation(),
        "seed_start_inclusive": SEEDS.start,
        "seed_end_inclusive": SEEDS.stop - 1,
        "simulator_board_count": len(simulation),
        "tournament_boards": tournament,
        "tournament_summary": official_stats,
        "simulator_summary": describe(simulation),
        "simulator_range_coverage": coverage,
        "sim_within_wheat_and_ore_ranges": len(seen_together),
        "same_size_comparison": {
            "subset_size": subset_size,
            "max_wheat_span": spans["WHEAT"],
            "max_ore_span": spans["ORE"],
            "subsets_equally_narrow_on_both": count,
            "all_simulator_subsets": total,
            "fraction": count / total,
        },
        "simulator_boards": simulation,
    }
    (ROOT / "result.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
