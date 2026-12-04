"""Analyze paired seat outcomes and latency from verified production research blocks."""

import argparse
import hashlib
import json
from math import isfinite
from pathlib import Path

import numpy as np

from colonist_rl.v9_research import check_block, digest, read, summarize, validate

BOOTSTRAP_SEED = 482911
BOOTSTRAP_DRAWS = 10_000
STUDY = Path(__file__).resolve().parent
ARM_POLICIES = {
    "v9": "v9",
    "forecast9": "v9-hand-forecast",
    "v10": "v10",
    "forecast10": "v10-hand-forecast",
}


def resolved(row):
    return type(row["won"]) is bool and row["terminated"] is True and row["truncated"] is False


def validate_measurements(row, forecast_enabled):
    for field in (
        "learner_decisions",
        "focal_quote_calls",
        "steps",
        "focal_offers",
        "focal_offers_accepted",
    ):
        if type(row[field]) is not int or row[field] < 0:
            raise ValueError(f"invalid {field} in game record")
    if resolved(row) and (
        type(row["winner"]) is not int
        or row["winner"] not in range(4)
        or row["won"] != (row["winner"] == row["seat"])
    ):
        raise ValueError("resolved game outcome contradicts its winning seat")
    for field in (
        "decision_latency_ms_mean",
        "decision_latency_ms_p95",
        "quote_latency_ms_mean",
        "quote_latency_ms_p95",
        "gameplay_latency_seconds",
    ):
        if type(row[field]) not in (float, int) or not isfinite(row[field]) or row[field] < 0:
            raise ValueError(f"invalid {field} in game record")
    tracker = row.get("hand_tracker")
    if forecast_enabled:
        if not isinstance(tracker, dict) or tracker["observers"] != [row["seat"]]:
            raise ValueError("missing focal observer tracker in candidate record")
        if not isfinite(tracker["update_ms_total"]) or tracker["update_ms_total"] < 0:
            raise ValueError("invalid tracker maintenance timing")
    elif tracker is not None:
        raise ValueError("incumbent unexpectedly used an experimental tracker")


def load_blocks(panel, cache):
    manifest = read(panel / "manifest.json")
    spec, identity = validate(manifest["spec"]), manifest["identity"]
    canonical = (
        "development.json"
        if spec["role"] == "development"
        else "v10-confirmation.json"
        if spec["reference"] == "v10"
        else "confirmation.json"
    )
    protocol = (STUDY / canonical).read_bytes()
    if spec != json.loads(protocol):
        raise ValueError(f"panel assignment differs from corrected {canonical}")
    if spec["role"] == "confirmation":
        freeze = json.loads((STUDY / "freeze.json").read_text())
        if hashlib.sha256(protocol).hexdigest() != freeze["manifests"][canonical]:
            raise ValueError(f"{canonical} no longer matches the confirmation freeze")
        source_files = {
            path.removeprefix("src/colonist_rl/"): sha
            for path, sha in freeze["sources_and_weights"].items()
        }
        if identity["source"] != digest(source_files):
            raise ValueError("confirmation package identity differs from the freeze")
    results = read(panel / "results.json")
    artifacts = results["artifacts"]
    expected = {f"{arm}/{board}" for arm in spec["arms"] for board in spec["boards"]}
    if set(artifacts) != expected:
        raise ValueError("missing or extra scored board assignments")
    blocks = {}
    for arm, policy in spec["arms"].items():
        if policy != ARM_POLICIES.get(arm):
            raise ValueError(f"unexpected policy for {arm}")
        for board in spec["boards"]:
            binding = {
                "board": board,
                "policy": policy,
                "identity": identity,
                "opponents": spec["opponent_lineup"],
                "max_game_steps": spec["max_game_steps"],
            }
            key = digest(binding)
            if artifacts[f"{arm}/{board}"] != key:
                raise ValueError(f"mismatched cache key for {arm}/{board}")
            block = read(cache / f"{key}.json")
            check_block(block, binding)
            for row in block["rows"]:
                if type(row["seat"]) is not int:
                    raise ValueError("invalid game seat")
                validate_measurements(row, policy.endswith("-hand-forecast"))
            blocks[arm, board] = block
    if results["comparisons"] != summarize(spec, blocks)["comparisons"]:
        raise ValueError("published runner comparison disagrees with scored block outcomes")
    return spec, blocks


def finite(value):
    return float(value) if np.isfinite(value) else None


def interval(point, draws):
    # A bootstrap result is undefined if a draw has no qualifying calls in an arm.
    bounds = np.quantile(draws, [0.025, 0.975]).tolist() if np.isfinite(draws).all() else None
    return {"mean": finite(point), "board_ci95": bounds}


def game_arrays(ordered):
    def values(fn):
        return np.array([[fn(row) for row in board] for board in ordered])

    decision_calls = values(lambda r: r["learner_decisions"])
    quote_calls = values(lambda r: r["focal_quote_calls"])
    dmean = values(lambda r: r["decision_latency_ms_mean"])
    qmean = values(lambda r: r["quote_latency_ms_mean"])
    # Each row of every array is one board; columns are the four focal seats.
    one = np.ones_like(quote_calls)
    return {
        "mean_game_decision_ms_per_call": (dmean, decision_calls > 0, "mean"),
        "mean_game_quote_ms_per_call": (qmean, quote_calls > 0, "mean"),
        "median_game_decision_p95_ms": (
            values(lambda r: r["decision_latency_ms_p95"]),
            decision_calls > 0,
            "median",
        ),
        "median_game_quote_p95_ms": (
            values(lambda r: r["quote_latency_ms_p95"]),
            quote_calls > 0,
            "median",
        ),
        "quote_ms_per_call": (qmean, quote_calls, "mean"),
        "mean_game_decision_total_ms": (dmean * decision_calls, one, "mean"),
        "mean_game_quote_total_ms": (qmean * quote_calls, one, "mean"),
        "mean_game_seconds": (values(lambda r: r["gameplay_latency_seconds"]), one, "mean"),
        "tracker_ms_per_game": (
            values(lambda r: r.get("hand_tracker", {}).get("update_ms_total", 0.0)),
            one,
            "mean",
        ),
        "avg_steps": (values(lambda r: r["steps"]), one, "mean"),
    }


def estimate(metric, board_indices):
    values, weights, operation = metric
    observations = values[board_indices].reshape(len(board_indices), -1)
    weights = weights[board_indices].reshape(observations.shape)
    if operation == "median":
        return np.ma.median(np.ma.masked_array(observations, mask=weights == 0), axis=1).filled(
            np.nan
        )
    totals = weights.sum(axis=1)
    return np.divide(
        (observations * weights).sum(axis=1),
        totals,
        out=np.full(len(totals), np.nan),
        where=totals > 0,
    )


def game_summary(ordered):
    rows = [r for board in ordered for r in board]
    unresolved = sum(not resolved(r) for r in rows)
    wins = sum(r["won"] is True for r in rows if resolved(r))
    return {
        "games": len(rows),
        "unresolved_games": unresolved,
        "resolved_wins": wins,
        "wins": None if unresolved else wins,
        "decision_calls": sum(r["learner_decisions"] for r in rows),
        "games_with_decision_calls": sum(r["learner_decisions"] > 0 for r in rows),
        "outgoing_quote_calls": sum(r["focal_quote_calls"] for r in rows),
        "games_with_quote_calls": sum(r["focal_quote_calls"] > 0 for r in rows),
        "offers": sum(r["focal_offers"] for r in rows),
        "deals": sum(r["focal_offers_accepted"] for r in rows),
    }


def compare(blocks, boards, incumbent, candidate):
    arms = [incumbent, candidate]
    ordered = {
        a: [sorted(blocks[a, b]["rows"], key=lambda row: row["seat"]) for b in boards] for a in arms
    }
    summaries = {a: game_summary(ordered[a]) for a in arms}
    per_board = {b: {} for b in boards}
    board_count = len(boards)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = rng.integers(0, board_count, size=(BOOTSTRAP_DRAWS, board_count))
    all_boards = np.arange(board_count)[None, :]
    single_boards = all_boards.T
    metrics = {a: game_arrays(ordered[a]) for a in arms}
    differences = {}
    for name in metrics[incumbent]:
        before, after = (metrics[a][name] for a in arms)
        control = estimate(before, all_boards)[0]
        treatment = estimate(after, all_boards)[0]
        summaries[incumbent][name] = finite(control)
        summaries[candidate][name] = finite(treatment)
        differences[name] = interval(
            treatment - control, estimate(after, draws) - estimate(before, draws)
        )
        single_delta = estimate(after, single_boards) - estimate(before, single_boards)
        for b, delta in zip(boards, single_delta, strict=True):
            per_board[b].setdefault("timing_and_step_differences", {})[name] = finite(delta)

    gained = lost = unresolved_pairs = 0
    board_changes = []
    for index, board in enumerate(boards):
        old, new = (ordered[a][index] for a in arms)
        deltas = [
            int(y["won"]) - int(x["won"]) if resolved(x) and resolved(y) else None
            for x, y in zip(old, new, strict=True)
        ]
        per_board[board]["seat_win_differences"] = deltas
        gained += deltas.count(1)
        lost += deltas.count(-1)
        unresolved_pairs += deltas.count(None)
        if None not in deltas:
            board_changes.append(sum(deltas) / 4)

    win_change = None
    if not unresolved_pairs:
        means = np.array(board_changes)
        win_change = interval(means.mean(), means[draws].mean(axis=1))
    return {
        "incumbent": summaries[incumbent],
        "candidate": summaries[candidate],
        "unresolved": sum(summaries[a]["unresolved_games"] for a in arms),
        "unresolved_pairs": unresolved_pairs,
        "wins_gained": None if unresolved_pairs else gained,
        "wins_lost": None if unresolved_pairs else lost,
        "win_rate_change": win_change,
        "latency_and_step_changes": differences,
        "boards": per_board,
        "bootstrap": {"unit": "board", "draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED},
    }


def analyze(cache, panels):
    result = {}
    for panel in panels:
        spec, blocks = load_blocks(panel, cache)
        if panel.name in result:
            raise ValueError("repeated panel output name")
        result[panel.name] = {
            forecast: compare(blocks, spec["boards"], incumbent, forecast)
            for incumbent, forecast in (("v9", "forecast9"), ("v10", "forecast10"))
            if incumbent in spec["arms"]
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--panels", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = analyze(args.cache, args.panels)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
