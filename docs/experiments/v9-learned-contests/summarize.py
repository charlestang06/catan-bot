"""Summarize completed production-harness panels from their verified cached blocks."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from colonist_rl.v9_research import check_block, digest, read


def summarize(panel, cache):
    manifest = read(panel / "manifest.json")
    spec = manifest["spec"]
    results = read(panel / "results.json")
    rows = {}
    for arm, name in spec["arms"].items():
        rows[arm] = []
        for board in spec["boards"]:
            key = results["artifacts"][f"{arm}/{board}"]
            binding = {
                "identity": manifest["identity"],
                "board": board,
                "policy": name,
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            assert key == digest(binding)
            block = read(cache / f"{key}.json")
            check_block(block, binding)
            rows[arm].extend(sorted(block["rows"], key=lambda row: row["seat"]))
    base = rows[spec["reference"]]
    stats = {}
    # Draw whole boards with replacement. Seat rotations share the same physical board.
    picks = np.random.default_rng(172950).integers(
        len(spec["boards"]), size=(20000, len(spec["boards"]))
    )
    for arm, games in rows.items():
        decisions = sum(g["learner_decisions"] for g in games)
        changes = Counter()
        for game in games:
            changes.update(game.get("research_changes", {}))
        unresolved = sum(
            type(g["won"]) is not bool or not g["terminated"] or g["truncated"] for g in games
        )
        stats[arm] = {
            "games": len(games),
            "unresolved": unresolved,
            "wins": None if unresolved else sum(g["won"] for g in games),
            "mean_points": np.mean([g["victory_points"] for g in games]),
            "changed_games": sum(bool(g.get("research_changes")) for g in games),
            "change_counts": dict(changes),
            "mean_decision_ms": sum(
                g["decision_latency_ms_mean"] * g["learner_decisions"] for g in games
            )
            / decisions,
            "median_game_p95_ms": np.median([g["decision_latency_ms_p95"] for g in games]),
            "followup_offers": sum(g["focal_followup_offers"] for g in games),
            "multi_recipient_offers": sum(g["focal_multi_recipient_offers"] for g in games),
        }
        comparison = results["comparisons"].get(arm)
        if comparison:
            stats[arm].update(comparison)
            if comparison["resolved"]:
                diff = np.array(
                    [int(g["won"]) - int(b["won"]) for g, b in zip(games, base, strict=True)]
                )
                assert np.isclose(diff.mean(), comparison["win_rate_difference"])
                stats[arm]["board_bootstrap_95"] = np.quantile(
                    diff.reshape(-1, 4).mean(1)[picks].mean(1), [0.025, 0.975]
                ).tolist()
    return {
        "role": spec["role"],
        "source": manifest["identity"]["source"],
        "boards": spec["boards"],
        "statistics": stats,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["panel", "cache", "output"]:
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(summarize(args.panel, args.cache), indent=2) + "\n")
