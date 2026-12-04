"""Audit a named outgoing policy's trades against matched V9 production game receipts."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from analyze import FIELDS, paired, panel

from colonist_rl.v9_research import read

BOOTSTRAPS = 40_000
SEED = 552017
# Each row is a ratio of sums; a denominator of "games" produces a per-game mean.
METRICS = {
    "win_rate": ("won", "games"),
    "final_vp": ("victory_points", "games"),
    "paid_per_acquired": ("focal_cards_paid", "focal_cards_acquired"),
    "cards_paid": ("focal_cards_paid", "games"),
    "cards_acquired": ("focal_cards_acquired", "games"),
    "net_cards": ("net_cards", "games"),
    "cards_acquired_per_accepted_offer": ("focal_cards_acquired", "focal_offers_accepted"),
    "outgoing_offers": ("focal_offers", "games"),
    "quote_evaluations": ("focal_quote_calls", "games"),
    "accepted_outgoing_offers": ("focal_offers_accepted", "games"),
    "outgoing_acceptance_fraction": ("focal_offers_accepted", "focal_offers"),
    "posted_per_quote_evaluation": ("focal_offers", "focal_quote_calls"),
    "deal_turns": ("focal_deal_turns", "games"),
    "deal_turns_with_later_purchase": ("focal_deal_turns_with_later_purchase", "games"),
    "purchase_fraction_of_deal_turns": ("focal_deal_turns_with_later_purchase", "focal_deal_turns"),
    "focal_rolls": ("rolls", "games"),
    "acquired_per_focal_roll": ("focal_cards_acquired", "rolls"),
    "paid_per_focal_roll": ("focal_cards_paid", "rolls"),
    "accepted_offers_per_focal_roll": ("focal_offers_accepted", "rolls"),
    "city_reached_fraction": ("city", "games"),
    "city_by_table_turn_40_fraction": ("city_by_turn_40", "games"),
    "first_city_turn_among_builders": ("city_turn", "city"),
    "first_city_turn_on_paired_city_games": ("common_city_turn", "common_city"),
}


def values(row, partner):
    city = row["first_focal_city_turn"]
    common = city is not None and partner["first_focal_city_turn"] is not None
    return {
        **row,
        "games": 1,
        "rolls": row["action_kind_counts"].get("ROLL", 0),
        "net_cards": row["focal_cards_acquired"] - row["focal_cards_paid"],
        "city": int(city is not None),
        "city_by_turn_40": int(city is not None and city <= 40),
        "city_turn": city or 0,
        "common_city": int(common),
        "common_city_turn": city if common else 0,
    }


def ratio(pairs):
    numerator, denominator = pairs[..., 0], pairs[..., 1]
    return np.divide(
        numerator, denominator, out=np.full(numerator.shape, np.nan), where=denominator != 0
    )


def finite(value):
    return float(value) if np.isfinite(value) else None


def describe(groups, arm="adaptive"):
    rng = np.random.default_rng(SEED)
    totals = np.zeros((2, len(METRICS), 2))
    block_stats, game_stats, resampled = [], [], None
    for left, right in groups:
        if left.keys() != right.keys():
            raise ValueError("Paired board/seat keys differ")
        boards = sorted({b for b, _ in left})
        matrix = []
        for board in boards:
            games = []
            for seat in range(4):
                a, b = left[board, seat], right[board, seat]
                if any(
                    r["truncated"] or not r["terminated"] or type(r["won"]) is not bool
                    for r in (a, b)
                ):
                    raise ValueError("Unresolved game in paired market analysis")
                sides = [values(a, b), values(b, a)]
                games.append([[[v[n], v[d]] for n, d in METRICS.values()] for v in sides])
            matrix.append(games)
        matrix = np.asarray(matrix, dtype=float)
        game_stats.append(ratio(matrix).reshape(-1, 2, len(METRICS)))
        blocks = matrix.sum(axis=1)
        totals += blocks.sum(axis=0)
        block_stats.append(ratio(blocks))
        # Use multinomial board multiplicities: all four matched seat pairs travel together.
        weights = rng.multinomial(
            len(boards), np.full(len(boards), 1 / len(boards)), size=BOOTSTRAPS
        )
        draws = (weights @ blocks.reshape(len(boards), -1)).reshape(-1, 2, len(METRICS), 2)
        resampled = draws if resampled is None else resampled + draws
    board, game, baseline, bootstrap = (
        np.concatenate(block_stats),
        np.concatenate(game_stats),
        ratio(totals),
        ratio(resampled),
    )
    metrics = {}
    for i, k in enumerate(METRICS):
        board_diff = board[:, 1, i] - board[:, 0, i]
        game_diff = game[:, 1, i] - game[:, 0, i]
        bs = bootstrap[:, 1, i] - bootstrap[:, 0, i]
        finite_draws = bs[np.isfinite(bs)]
        metrics[k] = {
            "reference": finite(baseline[0, i]),
            arm: finite(baseline[1, i]),
            "difference": finite(baseline[1, i] - baseline[0, i]),
            "paired_board_bootstrap_95": np.quantile(finite_draws, [0.025, 0.975]).tolist()
            if len(finite_draws)
            else None,
            "bootstrap_valid_replicates": len(finite_draws),
            "median_paired_board_difference": finite(np.nanmedian(board_diff))
            if np.isfinite(board_diff).any()
            else None,
            "paired_boards_with_defined_difference": int(np.isfinite(board_diff).sum()),
            "median_paired_game_difference": finite(np.nanmedian(game_diff))
            if np.isfinite(game_diff).any()
            else None,
            "paired_games_with_defined_difference": int(np.isfinite(game_diff).sum()),
            "reference_sum_and_denominator": totals[0, i].astype(int).tolist(),
            f"{arm}_sum_and_denominator": totals[1, i].astype(int).tolist(),
        }
    counts = Counter()
    for _, right in groups:
        for r in right.values():
            counts.update(r.get("trade_changes", {}))
    return {
        "metrics": metrics,
        "paired_wins": paired(groups),
        f"{arm}_quote_counters": dict(sorted(counts.items())),
    }


def analyze(records, cache, *, arm="adaptive", selector="v10-adaptive-market", role="development"):
    stages = {f: read(records / f / "manifest.json")["spec"] for f in FIELDS}
    groups = {}
    all_boards = set()
    for field, spec in stages.items():
        if (
            spec["role"] != role
            or arm == "reference"
            or spec["arms"].get(arm) != selector
            or spec["arms"].get("reference") != "v9-discard-value"
        ):
            raise ValueError(f"Expected {role} receipts for {arm} ({selector}) and pinned V9")
        if all_boards.intersection(spec["boards"]):
            raise ValueError("Fields share boards; stratified analysis requires distinct fields")
        all_boards.update(spec["boards"])
        arms = panel(records / field, cache)
        groups[field] = arms["reference"], arms[arm]
    return {
        "stage": records.name,
        "method": {
            "population": f"Resolved games in verified production receipts; reference and {arm} share board and focal seat within each field.",
            "metrics": "Counts are per-game means. Ratios pool numerators and denominators. Wins and fractions are 0–1. Price counts resource cards paid per acquired card on settled focal outgoing offers only.",
            "market": "A quote evaluation can return no offer. A later purchase counts once per settled focal proposer turn and can also use resources from other sources.",
            "city": "Inclusive table turn 40 fixes a common early landmark. Conditional first-city means omit nonbuilders; paired-city means use only game pairs where both built a city.",
            "intervals": f"Descriptive paired board-cluster percentile bootstrap, {BOOTSTRAPS} replicates, seed {SEED}, stratified by field for overall. Ratios are recomputed per replicate. Medians omit undefined paired differences. No multiplicity or policy-selection adjustment.",
        },
        "assignments": {
            f: {"boards": stages[f]["boards"], "opponents": stages[f]["opponent_lineup"]}
            for f in FIELDS
        },
        "overall": describe(list(groups.values()), arm),
        "fields": {f: describe([g], arm) for f, g in groups.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arm", default="adaptive")
    parser.add_argument("--selector", default="v10-adaptive-market")
    parser.add_argument("--role", choices=("development", "confirmation"), default="development")
    args = parser.parse_args()
    answer = analyze(args.records, args.cache, arm=args.arm, selector=args.selector, role=args.role)
    args.output.write_text(json.dumps(answer, indent=2, allow_nan=False) + "\n")
