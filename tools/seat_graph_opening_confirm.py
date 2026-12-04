"""Fresh two-arm confirmation of the frozen supervised opening policy against stock v8."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from itertools import product
from pathlib import Path
from statistics import mean

import torch

from colonist_rl import settlement_graph
from colonist_rl.contracts import RESOURCES
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.race_teacher_study import _interval
from tools.seat_graph_opening_match import (
    DEFAULT_REPORTS,
    DEFAULT_RUNS,
    control_source_hash,
    get_game,
    read_cached,
    repaired_model,
    validate_splits,
    write_cached,
)
from tools.seat_graph_study import runtime_identity, shared_rolls


def paired_game(job, *, cache, identity, checkpoint, weights, seed):
    board, seat = job
    path = cache / f"{board}-{seat}.json"
    cached = read_cached(path, board, seat, seed, identity)
    if cached is not None:
        return cached["row"]
    stock, stock_rolls = get_game(board, seat, seed, None)
    repaired, repaired_rolls = get_game(board, seat, seed, repaired_model(checkpoint, weights))
    shared_rolls(stock_rolls, repaired_rolls)
    row = {
        "board": board,
        "focal": seat,
        "chance_tape_seed": _key(seed, board, seat),
        "stock": stock,
        "repaired": repaired,
    }
    write_cached(
        path, {"board": board, "seat": seat, "seed": seed, "identity": identity, "row": row}
    )
    return row


def summarize(rows, boards):
    expected = list(product(sorted(boards), range(4)))
    if (
        not boards
        or len(set(boards)) != len(boards)
        or sorted((r["board"], r["focal"]) for r in rows) != expected
    ):
        raise ValueError("Each requested board requires all four seats exactly once")
    blocks = dict.fromkeys(sorted(boards), 0)
    gains = losses = both_sites = 0
    arms = {}
    for name in ("stock", "repaired"):
        games = [row[name] for row in rows]
        if any(g["winner"] not in range(4) or len(g["sites"]) != 2 for g in games):
            raise ValueError("Each game needs a winner and two placements")
        arms[name] = {
            "wins": sum(row[name]["winner"] == row["focal"] for row in rows),
            "expected_cards_per_36": mean(sum(g["resource_cards_per_36"]) for g in games),
            "without_wheat": sum(
                g["resource_cards_per_36"][RESOURCES.index("WHEAT")] == 0 for g in games
            ),
        }
    for row in rows:
        delta = int(row["repaired"]["winner"] == row["focal"]) - int(
            row["stock"]["winner"] == row["focal"]
        )
        gains += delta > 0
        losses += delta < 0
        blocks[row["board"]] += delta
        both_sites += row["repaired"]["sites"] == row["stock"]["sites"]
    return {
        "games_per_arm": len(rows),
        "arms": arms,
        "gains": gains,
        "losses": losses,
        "both_sites_match_stock": both_sites,
        "board_net_wins": blocks,
        "difference_pp": 100 * (gains - losses) / len(rows),
        "whole_board_bootstrap_95_pp": [100 * x for x in _interval(list(blocks.values()))]
        if len(boards) > 1
        else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=int, default=426156000)
    parser.add_argument("--boards", type=int, default=16)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--reports", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if min(args.workers, args.boards) < 1 or args.base < 0:
        parser.error("positive workers and boards and nonnegative base required")
    boards = list(range(args.base, args.base + args.boards))

    def read(stem):
        return json.loads((args.reports / (stem + ".json")).read_text())

    training = read("opening-repair-training")
    for receipt in (training, read("opening-repair-rl"), read("seat-graph-pilot")):
        validate_splits(boards, receipt)
    previous = read("opening-repair-match")
    previously_tested = set(previous["boards"]) | set(read("v8-match")["board_seeds"])
    previously_tested.update(r["board"] for r in read("four-player")["assignments"])
    if set(boards) & previously_tested:
        parser.error("Confirmation boards overlap earlier match boards")
    model_dir = args.runs / "opening-repair"
    checkpoint = model_dir / "model.pt"
    weights = training["model_weights_sha256"]
    repaired_model(checkpoint, weights)
    sources = control_source_hash()
    candidate_src = hashlib.sha256(Path(settlement_graph.__file__).read_bytes()).hexdigest()
    runtime = runtime_identity()
    if (weights, sources, candidate_src, runtime) != (
        previous["weights_sha256"]["repaired"],
        previous["control_source_sha256"],
        previous["candidate_source_sha256"],
        previous["runtime"],
    ):
        parser.error("The frozen model, engine, or source differs from the initial repair match")
    metadata = {
        "runtime": runtime,
        "control_source_sha256": sources,
        "candidate_source_sha256": candidate_src,
        "model_weights_sha256": weights,
        "checkpoint_sha256": hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    identity = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
    cache = args.runs / "opening-repair-confirmation-games"
    cache.mkdir(exist_ok=True, parents=True)
    run = partial(
        paired_game,
        cache=cache,
        identity=identity,
        checkpoint=checkpoint,
        weights=weights,
        seed=args.seed,
    )
    jobs = list(product(boards, range(4)))
    if args.workers == 1:
        torch.set_num_threads(1)
        rows = list(map(run, jobs))
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(args.workers, len(jobs)), initializer=_configure_worker
            ) as pool,
        ):
            pending = [pool.submit(run, j) for j in jobs]
            rows = []
            for future in as_completed(pending):
                rows.append(future.result())
                print(f"Completed {len(rows)}/{len(jobs)} assignments", flush=True)
    rows.sort(key=lambda r: (r["board"], r["focal"]))
    report = {
        "protocol": "Frozen warmstart against stock v8; three stock opponents, stock roads and continuation, no domestic offers, shared chance and four seats on each previously unseen board.",
        **metadata,
        "seed": args.seed,
        "boards": boards,
        "resources": list(RESOURCES),
        "summary": summarize(rows, boards),
        "assignments": rows,
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
