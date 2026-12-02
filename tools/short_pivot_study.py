"""Collect matched terminal labels for two-turn public Catan pivots and freeze a router."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np

from colonist_rl.adapters.observation_io import observation_to_dict, view_from_dict
from colonist_rl.joint_strategy import STRATEGIES, GuardedStrategy
from colonist_rl.midgame_router import MIN_TURN, pivot_decision
from colonist_rl.race_action_effects import _key
from colonist_rl.race_ssl import public_forecast_view
from colonist_rl.short_pivot import (
    DEADBAND,
    DURATION_OWN_TURNS,
    FEATURE_NAMES,
    ShortPivotModel,
    ShortPivotPolicy,
    find_opportunity,
    other_strategy,
)
from tools.joint_strategy_match import ChanceTape, _opponent, finish_game, new_match, play_setup
from tools.midgame_pivot_study import _board_interval, _fit_coefficients
from tools.race_teacher_study import _bytes, _sha, _source, _write
from tools.turn_win_study import _action

CALIBRATION_BOARDS = tuple(range(169195000, 169195028))
FRESH_BOARDS = tuple(range(169195100, 169195112))
CHECKPOINT_TURNS = (MIN_TURN, 28, 40, 52)
CHANCE_STREAMS = 2
RIDGE_PENALTY = 5.0


def _reach(driver, incumbent, tape, checkpoint):
    policy = GuardedStrategy(incumbent)
    other = GuardedStrategy(other_strategy(incumbent))
    last_turn = -1
    checks = 0
    while True:
        view = driver.view
        if view.player_id == driver.learner:
            action = _action(view, policy.act(view))
            turn = view.context.turn_number
            if turn >= checkpoint and turn > last_turn and pivot_decision(view):
                last_turn = turn
                checks += 1
                alternative = _action(view, other.act(view))
                if chance := find_opportunity(view, incumbent, action, alternative):
                    return view, chance, checks
        else:
            action = _opponent(driver, view)
        result = tape.step(driver, view, action)
        if result.truncated:
            raise ValueError("prefix truncated")
        if result.terminated:
            return None, None, checks


def _board(job):
    index, board, out, *recovery = job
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
        "checkpoint": checkpoint,
        "opening_sha256": _sha(observation_to_dict(public_forecast_view(opening))),
        "setup": journal,
        "roots": [],
    }
    prior_packet = (
        json.loads((recovery[0] / f"board-{board}.json").read_bytes()) if recovery else None
    )
    if prior_packet and any(
        _bytes(prior_packet[k]) != _bytes(v) for k, v in payload.items() if k != "roots"
    ):
        raise ValueError("archived setup did not match the exact prefix replay")
    prior_roots = {r["incumbent"]: r for r in prior_packet["roots"]} if prior_packet else {}

    for incumbent in STRATEGIES:
        driver = deepcopy(setup_driver)
        seed = _key(board, 195, 0)
        tape = ChanceTape(seed, driver)
        view, chance, checks = _reach(driver, incumbent, tape, checkpoint)
        row = {
            "incumbent": incumbent,
            "checks": checks,
            "prefix_seed": seed,
            "prefix_rolls": tape.rolls,
        }
        payload["roots"].append(row)
        prior = prior_roots.get(incumbent)
        if view is None:
            row["missing"] = "game_ended_before_eligible_root"
            if prior is not None and _bytes(row) != _bytes(prior):
                raise ValueError("archived missing root did not match the exact prefix replay")
            continue
        row.update(
            turn=view.context.turn_number,
            version=view.context.version,
            observation=observation_to_dict(view),
            features=chance.features,
            tags=chance.tags,
            actions=[
                view.legal_actions.index(action) for action in (chance.parent, chance.alternative)
            ],
            pairs=[],
        )
        row["root_sha256"] = _sha(row["observation"])
        if prior is not None:
            redacted = observation_to_dict(public_forecast_view(view))
            previous = row | {"observation": redacted, "root_sha256": _sha(redacted)}
            if any(_bytes(prior.get(k)) != _bytes(v) for k, v in previous.items() if k != "pairs"):
                raise ValueError("archived features or action indices did not match prefix replay")
            row["pairs"] = prior["pairs"]
            continue
        for stream in range(CHANCE_STREAMS):
            seed = _key(board, 195, 1 + stream)
            outcomes = {}
            for arm in ("keep", "short"):
                branch = deepcopy(driver)
                branch_tape = ChanceTape(seed, branch)
                exact = branch.view
                if exact != view:
                    raise ValueError("branch changed public root")
                policy = ShortPivotPolicy(incumbent, None)
                if arm == "short":
                    policy._enter(exact, chance, None, None)
                outcomes[arm] = finish_game(branch, policy, branch_tape) | {
                    "audit": policy.audit(),
                    "last_turn": branch.env.observe(seat).context.turn_number,
                }
            row["pairs"].append({"future_seed": seed, "outcomes": outcomes})
    _write(Path(out) / f"board-{board}.json", payload)
    return payload


def _validate_pair(row, seat, board, stream, pair, view, chance):
    keep, short = (pair["outcomes"][k] for k in ("keep", "short"))
    if (
        pair["future_seed"] != _key(board, 195, stream + 1)
        or any(a != b for a, b in zip(keep["rolls"], short["rolls"]))
        or any(
            type(r["won"]) is not bool
            or r["winner"] not in range(4)
            or r["won"] != (r["winner"] == seat)
            or r["steps"] <= row["version"]
            for r in (keep, short)
        )
    ):
        raise ValueError("paired terminal labels or chance coordinates differ")
    audit = short["audit"]
    restore_turn = row["turn"] + DURATION_OWN_TURNS * len(view.players)
    restored = short["last_turn"] >= restore_turn
    if (
        keep["audit"]["trigger_count"]
        or audit["trigger_count"] != 1
        or audit["restored_count"] != int(restored)
        or audit["triggers"][0]["turn"] != row["turn"]
        or _bytes(audit["triggers"][0]["action"]) != _bytes(chance.alternative.__dict__)
        or (restored and audit["restores"][0]["turn"] != restore_turn)
    ):
        raise ValueError("intervention did not run exactly two own turns where possible")


def samples_from(packets):
    samples = []
    seen = set()
    for packet in packets:
        board, seat = packet["board"], packet["seat"]
        if [row["incumbent"] for row in packet["roots"]] != list(STRATEGIES):
            raise ValueError("missing prefix incumbent")
        for row in packet["roots"]:
            if "missing" in row:
                continue
            key = board, row["incumbent"]
            view = view_from_dict(row["observation"])
            by_role = (
                GuardedStrategy(row["incumbent"]),
                GuardedStrategy(other_strategy(row["incumbent"])),
            )
            parent, alt = (_action(view, policy.act(view)) for policy in by_role)
            chance = find_opportunity(view, row["incumbent"], parent, alt)
            if (
                key in seen
                or row["root_sha256"] != _sha(row["observation"])
                or view.player_id != seat
                or view.context.version != row["version"]
                or view.context.turn_number != row["turn"]
                or row["turn"] < packet["checkpoint"]
                or chance is None
                or tuple(row["actions"])
                != tuple(view.legal_actions.index(a) for a in (parent, alt))
                or tuple(row["features"]) != chance.features
                or tuple(row["tags"]) != chance.tags
                or len(row["pairs"]) != CHANCE_STREAMS
            ):
                raise ValueError("root or public features failed replay")
            seen.add(key)
            for stream, pair in enumerate(row["pairs"]):
                _validate_pair(row, seat, board, stream, pair, view, chance)
            samples.append(
                row | {k: packet[k] for k in ("board", "seat", "table", "placement", "checkpoint")}
            )
    return samples


def _deltas(row):
    return tuple(
        int(p["outcomes"]["short"]["won"]) - int(p["outcomes"]["keep"]["won"]) for p in row["pairs"]
    )


def fit(rows):
    boards = np.asarray([row["board"] for row in rows])
    unique = np.unique(boards)
    if len(unique) < 3:
        raise ValueError("need three or more training boards")
    x = np.asarray([(1.0, *row["features"]) for row in rows])
    y = np.asarray([sum(_deltas(r)) / CHANCE_STREAMS for r in rows])
    penalty = np.diag((0.0,) + (RIDGE_PENALTY,) * len(FEATURE_NAMES))
    coeffs = _fit_coefficients(x, y, penalty)
    splits = []
    for board in unique:
        train = boards != board
        splits.append(_fit_coefficients(x[train], y[train], penalty))
    splits = np.asarray(splits)
    centered = splits - splits.mean(axis=0)
    cov = (len(unique) - 1) / len(unique) * centered.T @ centered
    return ShortPivotModel(tuple(coeffs.tolist()), tuple(map(tuple, cov.tolist())))


def _tally(rows):
    switched = [r for r in rows if r["enter"]]
    changed = Counter(d for r in switched for d in r["deltas"])
    missed = Counter(d for r in rows if not r["enter"] for d in r["deltas"])
    keep = sum(r["keep_wins"] for r in rows)
    return {
        "roots": len(rows),
        "paired_streams": len(rows) * CHANCE_STREAMS,
        "entries": len(switched),
        "keep_wins": keep,
        "always_short_wins": keep + sum(sum(r["deltas"]) for r in rows),
        "routed_wins": keep + changed[1] - changed[-1],
        "switch_stream_gains": changed[1],
        "switch_stream_losses": changed[-1],
        "withheld_stream_gains": missed[1],
        "withheld_stream_losses": missed[-1],
        "board_interval": _board_interval(rows),
    }


def cross_fit(rows):
    boards = sorted({r["board"] for r in rows})
    deltas = {board: fit([r for r in rows if r["board"] != board]) for board in boards}
    predictions = []
    for row in rows:
        mean, stderr = deltas[row["board"]].predict(tuple(row["features"]))
        realized = _deltas(row)
        enter = mean > max(DEADBAND, stderr)
        predictions.append(
            {
                k: row[k]
                for k in ("board", "seat", "incumbent", "turn", "tags", "table", "checkpoint")
            }
            | {
                "mean": mean,
                "stderr": stderr,
                "enter": enter,
                "deltas": realized,
                "applied_deltas": realized if enter else (0,) * CHANCE_STREAMS,
                "keep_wins": sum(p["outcomes"]["keep"]["won"] for p in row["pairs"]),
            }
        )
    return {
        "overall": _tally(predictions),
        "by_incumbent": {
            goal: _tally([r for r in predictions if r["incumbent"] == goal]) for goal in STRATEGIES
        },
        "by_table": {
            table: _tally([r for r in predictions if r["table"] == table])
            for table in ("heuristics", "mixed")
        },
        "predictions": predictions,
    }


def run(out, workers, boards=CALIBRATION_BOARDS, recovery=None):
    out.mkdir(parents=True, exist_ok=False)
    source = _source()
    source["runner"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    source["common_runner"] = hashlib.sha256(
        Path(__file__).with_name("joint_strategy_match.py").read_bytes()
    ).hexdigest()
    archive = None
    if recovery is not None:
        archive = {
            name: hashlib.sha256((recovery / name).read_bytes()).hexdigest()
            for name in ("intent.json", *(f"board-{board}.json" for board in boards))
        }
        _write(out / "collection-intent.json", json.loads((recovery / "intent.json").read_bytes()))
    _write(
        out / "intent.json",
        {
            "calibration_boards": boards,
            "untouched_standalone_boards": FRESH_BOARDS,
            "features": FEATURE_NAMES,
            "ridge_penalty": RIDGE_PENALTY,
            "chance_streams": CHANCE_STREAMS,
            "checkpoint_turns": CHECKPOINT_TURNS,
            "recovered_archive_sha256": archive,
            "source": source,
        },
    )
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        packets = []
        jobs = [
            (i, b, out, recovery) if recovery is not None else (i, b, out)
            for i, b in enumerate(boards)
        ]
        for packet in pool.map(_board, jobs):
            packets.append(packet)
            print(f"calibration board {packet['board']} complete", flush=True)
    rows = samples_from(packets)
    model = fit(rows)
    model_path = out / "frozen.json"
    _write(model_path, model.as_dict() | {"calibration_boards": boards})
    report = cross_fit(rows)
    report.update(
        missing_roots=sum("missing" in r for p in packets for r in p["roots"]),
        game_labels=len(rows) * CHANCE_STREAMS * 2,
        model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        elapsed_seconds=time.monotonic() - start,
    )
    _write(out / "summary.json", report)
    (out / "rows.json.gz").write_bytes(gzip.compress(_bytes(packets), mtime=0))
    print(json.dumps(report["overall"], sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--recover-public-roots", type=Path)
    args = parser.parse_args()
    run(args.out, args.workers, recovery=args.recover_public_roots)


if __name__ == "__main__":
    main()
