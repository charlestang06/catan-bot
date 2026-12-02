"""Fit and check an abstaining midgame pivot on paired corrected full games."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.joint_strategy import STRATEGIES, GuardedStrategy
from colonist_rl.midgame_router import (
    FEATURE_NAMES,
    MIN_TURN,
    MidgameModel,
    has_winning_route,
    midgame_features,
    pivot_decision,
)
from colonist_rl.race_action_effects import _key
from colonist_rl.race_ssl import public_forecast_view
from tools.joint_strategy_match import ChanceTape, _opponent, finish_game, new_match, play_setup
from tools.race_teacher_study import _bytes, _sha, _source, _write
from tools.turn_win_study import _action

CALIBRATION_BOARDS = tuple(range(169191000, 169191028))
CHECKPOINT_TURNS = (MIN_TURN, 28, 40, 52)
CHANCE_STREAMS = 2
RIDGE_PENALTY = 4.0


def _reach(driver, actor, prefix, checkpoint):
    last_examined = -1
    skipped_proofs = []
    while True:
        view = driver.view
        if view.player_id == driver.learner:
            turn = view.context.turn_number
            if turn >= checkpoint and turn > last_examined and pivot_decision(view):
                last_examined = turn
                if not has_winning_route(view):
                    return view, skipped_proofs
                skipped_proofs.append(turn)
            action = _action(view, actor.act(view))
        else:
            action = _opponent(driver, view)
        result = prefix.step(driver, view, action)
        if result.truncated:
            raise ValueError("calibration prefix truncated before checkpoint")
        if result.terminated:
            return None, skipped_proofs


def _capture_board(job):
    index, board, out = job
    seat = index % 4
    table = ("heuristics", "mixed")[(index // 4) % 2]
    placement = ("raw", "recipe")[(index // 8) % 2]
    checkpoint = CHECKPOINT_TURNS[(index // 4 + seat) % len(CHECKPOINT_TURNS)]
    setup_driver = new_match(board, seat, table)
    opening, journal = play_setup(setup_driver, placement)
    payload = {
        "board": board,
        "seat": seat,
        "table": table,
        "placement": placement,
        "requested_turn": checkpoint,
        "opening_sha256": _sha(observation_to_dict(public_forecast_view(opening))),
        "setup": journal,
        "roots": [],
    }
    for profile in STRATEGIES:
        driver = deepcopy(setup_driver)
        prefix_seed = _key(board, 191, 0)
        prefix = ChanceTape(prefix_seed, driver)
        view, skipped_proofs = _reach(driver, GuardedStrategy(profile), prefix, checkpoint)
        row = {
            "profile": profile,
            "prefix_seed": prefix_seed,
            "skipped_winning_routes": skipped_proofs,
            "prefix_rolls": prefix.rolls,
        }
        payload["roots"].append(row)
        if view is None:
            row["missing"] = "game_ended_before_eligible_root"
            continue
        public = public_forecast_view(view)
        row.update(
            turn=view.context.turn_number,
            version=view.context.version,
            observation=observation_to_dict(public),
            features=midgame_features(public),
            first_actions={
                goal: view.legal_actions.index(_action(view, GuardedStrategy(goal).act(view)))
                for goal in STRATEGIES
            },
            pairs=[],
        )
        row["root_sha256"] = _sha(row["observation"])
        for stream in range(CHANCE_STREAMS):
            future_seed = _key(board, 191, stream + 1)
            outcomes = {}
            for goal in STRATEGIES:
                branch = deepcopy(driver)
                tape = ChanceTape(future_seed, branch)
                if public_forecast_view(branch.view) != public:
                    raise ValueError("branching changed the acting player's public root")
                outcomes[goal] = finish_game(branch, GuardedStrategy(goal), tape)
            if any(a != b for a, b in zip(*(outcomes[goal]["rolls"] for goal in STRATEGIES))):
                raise ValueError("the two game continuations did not share their dice")
            row["pairs"].append({"future_seed": future_seed, "outcomes": outcomes})
    _write(Path(out) / f"board-{board}.json", payload)
    return payload


def _sample_rows(packets):
    keys = set()
    samples = []
    for packet in packets:
        board, seat = packet["board"], packet["seat"]
        if [row["profile"] for row in packet["roots"]] != list(STRATEGIES):
            raise ValueError("both fixed strategies must supply a prefix")
        for row in packet["roots"]:
            if "missing" in row:
                continue
            key = board, row["profile"]
            if key in keys:
                raise ValueError("duplicate board and profile root")
            keys.add(key)
            view = view_from_dict(row["observation"])
            if (
                _sha(row["observation"]) != row["root_sha256"]
                or view.player_id != seat
                or not pivot_decision(view)
                or has_winning_route(view)
                or tuple(row["features"]) != midgame_features(view)
                or row["turn"] != view.context.turn_number
                or row["version"] != view.context.version
                or row["turn"] < packet["requested_turn"]
                or len(row["pairs"]) != CHANCE_STREAMS
            ):
                raise ValueError("calibration root or its feature encoding failed replay")
            for stream, pair in enumerate(row["pairs"]):
                outcomes = pair["outcomes"]
                if (
                    pair["future_seed"] != _key(board, 191, stream + 1)
                    or set(outcomes) != set(STRATEGIES)
                    or any(
                        a != b for a, b in zip(*(outcomes[goal]["rolls"] for goal in STRATEGIES))
                    )
                    or any(
                        type(end["won"]) is not bool
                        or end["winner"] not in range(4)
                        or end["won"] != (end["winner"] == seat)
                        or end["steps"] <= row["version"]
                        for end in outcomes.values()
                    )
                ):
                    raise ValueError("need complete, matched full-game labels for each future seed")
            samples.append(
                row
                | {
                    "board": board,
                    "seat": seat,
                    "table": packet["table"],
                    "placement": packet["placement"],
                    "checkpoint": packet["requested_turn"],
                }
            )
    return samples


def _deltas(row, prior="raw"):
    other = STRATEGIES[1 - STRATEGIES.index(prior)]
    return tuple(
        int(pair["outcomes"][other]["won"]) - int(pair["outcomes"][prior]["won"])
        for pair in row["pairs"]
    )


def _fit_coefficients(x, y, penalty):
    return np.linalg.solve(x.T @ x + penalty, x.T @ y)


def fit(rows):
    boards = np.asarray([row["board"] for row in rows])
    unique_boards = np.unique(boards)
    if len(unique_boards) < 3:
        raise ValueError("need at least three calibration boards for delete-board uncertainty")
    x = np.asarray([(1.0, *row["features"]) for row in rows])
    y = np.asarray([sum(_deltas(row)) / CHANCE_STREAMS for row in rows])
    penalty = np.diag((0.0, *((RIDGE_PENALTY,) * len(FEATURE_NAMES))))
    coefficients = _fit_coefficients(x, y, penalty)
    leave_one_out = np.asarray(
        [
            _fit_coefficients(x[boards != board], y[boards != board], penalty)
            for board in unique_boards
        ]
    )
    deviations = leave_one_out - leave_one_out.mean(axis=0)
    covariance = (len(unique_boards) - 1) / len(unique_boards) * deviations.T @ deviations
    return MidgameModel(tuple(coefficients.tolist()), tuple(map(tuple, covariance.tolist())))


def _board_interval(rows):
    by_board = {}
    for row in rows:
        values = by_board.setdefault(row["board"], [])
        values.extend(row["applied_deltas"])
    if len(by_board) < 3:
        return None
    clusters = tuple((sum(values), len(values)) for values in by_board.values())
    rng = random.Random(169191000)
    draws = []
    for _ in range(4000):
        selected = rng.choices(clusters, k=len(clusters))
        draws.append(sum(total for total, _ in selected) / sum(size for _, size in selected))
    draws.sort()
    return [draws[100], draws[3899]]


def _summarize(rows, *, include_interval=False):
    recommended = [row for row in rows if row["reason"] == "switch"]
    withheld = [row for row in rows if row["reason"] != "switch"]
    flips = [delta for row in recommended for delta in row["flip_deltas"]]
    skipped = [delta for row in withheld for delta in row["flip_deltas"]]
    return {
        "roots": len(rows),
        "recommended": len(recommended),
        "reasons": dict(Counter(row["reason"] for row in rows)),
        "switch_root_signs": dict(
            Counter(
                "gain" if d > 0 else "loss" if d < 0 else "tie"
                for row in recommended
                if (d := sum(row["flip_deltas"])) or d == 0
            )
        ),
        "switch_stream_gains": flips.count(1),
        "switch_stream_losses": flips.count(-1),
        "withheld_stream_gains": skipped.count(1),
        "withheld_stream_losses": skipped.count(-1),
        "keep_wins": sum(row["keep_wins"] for row in rows),
        "switch_rule_wins": sum(row["keep_wins"] + sum(row["applied_deltas"]) for row in rows),
        "always_raw_wins": sum(row["fixed_wins"]["raw"] for row in rows),
        "always_knight_city_wins": sum(row["fixed_wins"]["knight_city"] for row in rows),
        "no_uncertainty_rule_wins": sum(
            row["keep_wins"] + sum(row["deadband_only_deltas"]) for row in rows
        ),
        "root_actions_differ": sum(row["root_actions_differ"] for row in rows),
        **({"board_bootstrap_interval": _board_interval(rows)} if include_interval else {}),
    }


def cross_fit(samples):
    boards = sorted({row["board"] for row in samples})
    models = {board: fit([row for row in samples if row["board"] != board]) for board in boards}
    predictions = []
    for row in samples:
        board, prior = row["board"], row["profile"]
        model = models[board]
        mean, stderr = model.predict(tuple(row["features"]))
        target, reason = model.recommend(mean, stderr, prior)
        deltas = _deltas(row, prior)
        fixed_wins = {
            goal: sum(pair["outcomes"][goal]["won"] for pair in row["pairs"]) for goal in STRATEGIES
        }
        predictions.append(
            {
                "board": board,
                "seat": row["seat"],
                "profile": prior,
                "table": row["table"],
                "placement": row["placement"],
                "checkpoint": row["checkpoint"],
                "turn": row["turn"],
                "mean": mean,
                "stderr": stderr,
                "target": target,
                "reason": reason,
                "keep_wins": fixed_wins[prior],
                "fixed_wins": fixed_wins,
                "root_actions_differ": len(set(row["first_actions"].values())) > 1,
                "flip_deltas": deltas,
                "applied_deltas": deltas if target != prior else (0,) * CHANCE_STREAMS,
                "deadband_only_deltas": (
                    deltas
                    if model.recommend(mean, 0.0, prior)[0] != prior
                    else (0,) * CHANCE_STREAMS
                ),
            }
        )
    groups = ("profile", "table", "placement", "checkpoint")
    return {
        "overall": _summarize(predictions, include_interval=True),
        "strata": {
            field: {
                str(value): _summarize([row for row in predictions if row[field] == value])
                for value in sorted({row[field] for row in predictions})
            }
            for field in groups
        },
        "predictions": predictions,
    }


def run(out: Path, workers: int, boards=CALIBRATION_BOARDS):
    out.mkdir(parents=True, exist_ok=False)
    source = _source()
    source["runner"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    source["common_runner"] = hashlib.sha256(
        Path(__file__).with_name("joint_strategy_match.py").read_bytes()
    ).hexdigest()
    _write(
        out / "intent.json",
        {
            "boards": boards,
            "profiles": STRATEGIES,
            "target_turns": CHECKPOINT_TURNS,
            "chance_streams": CHANCE_STREAMS,
            "features": FEATURE_NAMES,
            "ridge_penalty": RIDGE_PENALTY,
            "source": source,
            "role": "calibration" if boards == CALIBRATION_BOARDS else "smoke",
        },
    )
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        packets = []
        jobs = [(index, board, out) for index, board in enumerate(boards)]
        for packet in pool.map(_capture_board, jobs):
            packets.append(packet)
            print(f"board {packet['board']} completed both calibration prefixes", flush=True)
    samples = _sample_rows(packets)
    frozen = fit(samples)
    report = cross_fit(samples)
    report["elapsed_seconds"] = time.monotonic() - start
    report["missing_roots"] = sum("missing" in row for p in packets for row in p["roots"])
    report["skipped_winning_routes"] = sum(
        len(row["skipped_winning_routes"]) for p in packets for row in p["roots"]
    )
    report["game_labels"] = len(samples) * CHANCE_STREAMS * len(STRATEGIES)
    report["mean_held_out_actual_delta"] = sum(sum(_deltas(row)) for row in samples) / (
        len(samples) * CHANCE_STREAMS
    )
    frozen_path = out / "frozen.json"
    _write(frozen_path, frozen.as_dict() | {"calibration_boards": boards})
    report["frozen_sha256"] = hashlib.sha256(frozen_path.read_bytes()).hexdigest()
    _write(out / "summary.json", report)
    (out / "rows.json.gz").write_bytes(gzip.compress(_bytes(packets), mtime=0))
    print(json.dumps(report["overall"], sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    run(args.out, args.workers, (7, 11, 21, 27) if args.smoke else CALIBRATION_BOARDS)


if __name__ == "__main__":
    main()
