"""Read both frozen production panels, verify their receipts, and compare paired seats."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from colonist_rl.v9_research import check_block, digest, read

FIELDS = ("human-proxy", "all-v9")
ARMS = ("champion", "learned")


def verified_games(panel, cache):
    manifest = read(panel / "manifest.json")
    spec = manifest["spec"]
    results = read(panel / "results.json")
    games = {}
    for arm in ARMS:
        games[arm] = []
        for board in spec["boards"]:
            binding = {
                "board": board,
                "identity": manifest["identity"],
                "policy": spec["arms"][arm],
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            key = results["artifacts"][f"{arm}/{board}"]
            assert digest(binding) == key
            block = read(cache / f"{key}.json")
            check_block(block, binding)
            games[arm].extend(sorted(block["rows"], key=lambda row: row["seat"]))
    return manifest, results, games


def resolved(row):
    return row["terminated"] and not row["truncated"] and type(row["won"]) is bool


def performance(games):
    unresolved = sum(not resolved(g) for g in games)
    changes = Counter()
    for g in games:
        changes.update(g.get("research_changes", {}))
    claims = [c for row in games for c in row["settlement_claims"]]
    return {
        "games": len(games),
        "unresolved": unresolved,
        "wins": None if unresolved else sum(g["won"] for g in games),
        "changed_games": sum(bool(g.get("research_changes")) for g in games),
        "changes": dict(changes),
        "settlements": len(claims),
        "contested_settlements": sum(bool(c["threat"]) for c in claims),
        "direct_threat_settlements": sum(c["threat"] == "direct" for c in claims),
        "mean_points": np.mean([g["victory_points"] for g in games]),
        "mean_action_ms": np.average(
            [g["decision_latency_ms_mean"] for g in games],
            weights=[g["learner_decisions"] for g in games],
        ),
        "median_game_p95_ms": np.median([g["decision_latency_ms_p95"] for g in games]),
    }


def interval(samples):
    return np.quantile(samples, [0.025, 0.975]).tolist()


def analyze(panels, cache):
    rng = np.random.default_rng(112370)
    report, samples, differences = {}, [], []
    all_games = {a: [] for a in ARMS}
    seen_boards = set()
    identity = None
    switches = []
    for field in FIELDS:
        manifest, results, games = verified_games(panels / field, cache)
        if identity is None:
            identity = manifest["identity"]
        assert identity == manifest["identity"]
        boards = manifest["spec"]["boards"]
        assert not seen_boards.intersection(boards)
        seen_boards.update(boards)
        for arm in ARMS:
            all_games[arm].extend(games[arm])
        stats = {arm: performance(rows) for arm, rows in games.items()}
        paired = results["comparisons"]["learned"].copy()
        if paired["resolved"]:
            deltas = []
            for old, candidate in zip(games["champion"], games["learned"], strict=True):
                assert (old["board_seed"], old["seat"]) == (
                    candidate["board_seed"],
                    candidate["seat"],
                )
                delta = int(candidate["won"]) - int(old["won"])
                deltas.append(delta)
                if delta:
                    switches.append(
                        {
                            "field": field,
                            "board": old["board_seed"],
                            "seat": old["seat"],
                            "change": delta,
                            "actions": candidate["research_changes"],
                            "champion_points": old["victory_points"],
                            "learned_points": candidate["victory_points"],
                        }
                    )
            assert (deltas.count(1), deltas.count(-1)) == (
                paired["wins_gained"],
                paired["wins_lost"],
            )
            per_board = np.array(deltas).reshape(len(boards), 4).mean(1)
            draws = rng.integers(len(boards), size=(20000, len(boards)))
            field_samples = per_board[draws].mean(1)
            paired["paired_win_difference_95"] = interval(field_samples)
            samples.append(field_samples)
            differences.append(per_board.mean())
        report[field] = {"boards": boards, "arms": stats, "paired": paired}
    pooled = {arm: performance(rows) for arm, rows in all_games.items()}
    eligible = len(samples) == len(FIELDS)
    decision = False
    if eligible:
        ci = interval(np.mean(samples, axis=0))
        pooled["paired"] = {
            "wins_gained": sum(s["change"] == 1 for s in switches),
            "wins_lost": sum(s["change"] == -1 for s in switches),
            "win_rate_difference": np.mean(differences),
            "paired_win_difference_95": ci,
        }
        decision = ci[0] > 0 and min(differences) >= 0
    return {
        "source": identity["source"],
        "fields": report,
        "pooled": pooled,
        "outcome_switches": switches,
        "meets_promotion_rule": bool(decision),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panels", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    config = parser.parse_args()
    config.output.write_text(json.dumps(analyze(config.panels, config.cache), indent=2) + "\n")
