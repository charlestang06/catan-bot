"""Paired test of the repaired settlement opener against the frozen pilot and stock v8."""

import argparse
import hashlib
import inspect
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache, partial
from itertools import product
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

import torch

from colonist_rl.contracts import RESOURCES
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.road_plan_value import board_production
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker, _single_thread_environment
from tools.joint_strategy_match import new_match
from tools.race_teacher_study import _interval
from tools.seat_graph_match import frozen_model
from tools.seat_graph_study import play, runtime_identity, shared_rolls

ARMS = ("stock", "legacy_ssl", "repaired", "rl")
DEFAULT_RUNS = Path("runs/hexn-reproduction")
DEFAULT_REPORTS = Path("docs/experiments/hexn-reproduction")


def validate_splits(boards, receipt):
    if not receipt["splits"]:
        raise ValueError("Missing training splits")
    evaluation = set(boards)
    known = set()
    for name, split in receipt["splits"].items():
        members = set(split)
        if not members or len(members) != len(split) or known.intersection(members):
            raise ValueError(f"Empty or overlapping boards in {name}")
        if evaluation.intersection(members):
            raise ValueError(f"Evaluation boards overlap {name} boards")
        known.update(members)


def control_source_hash():
    # Include simulator, policies and evaluation code actually read from disk. The
    # new inference module does not affect either of the reusable control games.
    import colonist_rl
    from tools import joint_strategy_match, seat_graph_match, seat_graph_study

    root = Path(colonist_rl.__file__).parent
    candidate_only = {"settlement_graph.py", "planner/learned_settlement.py"}
    files = sorted(
        p for p in root.rglob("*.py") if p.relative_to(root).as_posix() not in candidate_only
    )
    tool_files = tuple(
        Path(m.__file__) for m in (joint_strategy_match, seat_graph_match, seat_graph_study)
    )
    digest = hashlib.sha256()
    for path in (*files, *tool_files):
        digest.update(str(path.relative_to(root) if path in files else path.name).encode())
        digest.update(path.read_bytes())
    digest.update(inspect.getsource(get_game).encode())
    return digest.hexdigest()


def get_game(board, seat, seed, model):
    episode = play(board, seat, seed, model=model)
    picks = [r for r in episode.decisions if r.view.player_id == seat]
    if len(picks) != 2:
        raise ValueError("Expected both focal settlements")
    sites = [r.view.legal_actions[r.index].target for r in picks]
    pips = board_production(picks[0].view.board).pips[sites].sum(axis=0)
    return {
        "winner": episode.winner,
        "sites": sites,
        "resource_cards_per_36": pips.tolist(),
    }, [list(roll) for roll in episode.rolls]


def cached_controls(cache, board, seat, seed, identity, legacy_path, weights):
    path = cache / f"{board}-{seat}.json"
    if existing := read_cached(path, board, seat, seed, identity):
        return existing
    stock, stock_rolls = get_game(board, seat, seed, None)
    model = frozen_model(legacy_path, "ssl_on", weights)
    legacy, legacy_rolls = get_game(board, seat, seed, model)
    shared_rolls(stock_rolls, legacy_rolls)
    record = {
        "identity": identity,
        "board": board,
        "seat": seat,
        "seed": seed,
        "stock": stock,
        "legacy_ssl": legacy,
        "rolls": max((stock_rolls, legacy_rolls), key=len),
    }
    return write_cached(path, record)


def read_cached(path, board, seat, seed, identity):
    if not path.exists():
        return None
    record = json.loads(path.read_text())
    if (record["identity"], record["board"], record["seat"], record["seed"]) != (
        identity,
        board,
        seat,
        seed,
    ):
        raise ValueError(f"Stale results in {path}; use a fresh cache directory")
    return record


def write_cached(path, record):
    with NamedTemporaryFile(mode="w", prefix=path.name, dir=path.parent, delete=False) as temp:
        json.dump(record, temp, allow_nan=False)
    Path(temp.name).replace(path)
    return record


@lru_cache(maxsize=2)
def repaired_model(path, weights):
    from colonist_rl.settlement_graph import load_opening_policy

    return load_opening_policy(path, expected_weights_sha256=weights)


def assignment(job, *, seed, cache, identity, legacy_path, legacy_weights, candidates):
    board, seat = job
    controls = cached_controls(cache, board, seat, seed, identity, legacy_path, legacy_weights)
    row = {
        "board": board,
        "focal": seat,
        "chance_tape_seed": _key(seed, board, seat),
        "stock": controls["stock"],
        "legacy_ssl": controls["legacy_ssl"],
    }
    longest = controls["rolls"]
    for tag, (path, weights, arm_identity) in candidates.items():
        result_path = cache / f"{board}-{seat}-{tag}.json"
        record = read_cached(result_path, board, seat, seed, arm_identity)
        if record is None:
            game, rolls = get_game(board, seat, seed, repaired_model(path, weights))
            shared_rolls(longest, rolls)
            record = write_cached(
                result_path,
                {
                    "board": board,
                    "seat": seat,
                    "seed": seed,
                    "identity": arm_identity,
                    "game": game,
                    "rolls": rolls,
                },
            )
        shared_rolls(longest, record["rolls"])
        longest = max((longest, record["rolls"]), key=len)
        row[tag] = record["game"]
    return row


def summarize(rows):
    boards = sorted({r["board"] for r in rows})
    keys = [(r["board"], r["focal"]) for r in rows]
    if not keys or sorted(keys) != list(product(boards, range(4))):
        raise ValueError("Require all four seats exactly once for each board")
    summary = {}
    for tag in ARMS:
        games = [r[tag] for r in rows]
        summary[tag] = {
            "wins": sum(g["winner"] == r["focal"] for g, r in zip(games, rows, strict=True)),
            "expected_cards_per_36": mean(sum(g["resource_cards_per_36"]) for g in games),
            "without_wheat": sum(
                g["resource_cards_per_36"][RESOURCES.index("WHEAT")] == 0 for g in games
            ),
            "distinct_resources": mean(
                sum(x > 0 for x in g["resource_cards_per_36"]) for g in games
            ),
            "first_site_matches_stock": sum(
                g["sites"][0] == r["stock"]["sites"][0] for r, g in zip(rows, games, strict=True)
            ),
            "both_sites_match_stock": sum(
                g["sites"] == r["stock"]["sites"] for r, g in zip(rows, games, strict=True)
            ),
            "first_site_at_port": sum(g["first_site_at_port"] for g in games),
        }
    comparisons = {}
    for tag, reference in (
        ("rl", "legacy_ssl"),
        ("rl", "stock"),
        ("rl", "repaired"),
        ("repaired", "legacy_ssl"),
        ("repaired", "stock"),
        ("legacy_ssl", "stock"),
    ):
        blocks = dict.fromkeys(boards, 0)
        gains = losses = 0
        for r in rows:
            delta = int(r[tag]["winner"] == r["focal"]) - int(r[reference]["winner"] == r["focal"])
            gains += delta > 0
            losses += delta < 0
            blocks[r["board"]] += delta
        comparisons[f"{tag}_minus_{reference}"] = {
            "gains": gains,
            "losses": losses,
            "board_net_wins": blocks,
            "difference_pp": (gains - losses) * 100 / len(rows),
            "whole_board_bootstrap_95_pp": [100 * x for x in _interval(list(blocks.values()))]
            if len(boards) > 1
            else None,
        }
    return {"games_per_arm": len(rows), "arms": summary, "comparisons": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=int, default=426152000)
    parser.add_argument("--boards", type=int, default=8)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--reports", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument(
        "--cache-dir", type=Path, help="Reusable matched games; defaults under --runs"
    )
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument(
        "--controls-only",
        action="store_true",
        help="Prepare or resume the stock and frozen pilot games while the repair trains",
    )
    stage.add_argument(
        "--warmstart-only",
        action="store_true",
        help="Cache the frozen imitation opener before the RL checkpoint is ready",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.base < 0 or min(args.boards, args.workers) < 1:
        parser.error("base must be nonnegative; workers and boards must be positive")
    if not (args.controls_only or args.warmstart_only) and not args.output:
        parser.error("--output is required for a complete match")
    cache = args.cache_dir or args.runs / "opening-repair-match-controls"
    boards = list(range(args.base, args.base + args.boards))
    legacy = json.loads((args.reports / "seat-graph-pilot.json").read_text())
    validate_splits(boards, legacy)
    diagnosed = json.loads((args.reports / "v8-match.json").read_text())["board_seeds"]
    if set(diagnosed).intersection(boards):
        parser.error(
            "The original diagnostic match was used to design this repair; choose fresh boards"
        )
    old = legacy["training"]["ssl_on"]["model_weights_sha256"]
    legacy_path = args.runs / "seat-graph-pilot" / "ssl_on.pt"
    frozen_model(legacy_path, "ssl_on", old)
    registry = {"legacy_ssl": old}
    runtime = runtime_identity()
    sources = control_source_hash()
    identity = hashlib.sha256(
        json.dumps([runtime, sources, old], sort_keys=True).encode()
    ).hexdigest()
    candidates = {}
    if not args.controls_only:
        from colonist_rl import settlement_graph

        model_source = hashlib.sha256(Path(settlement_graph.__file__).read_bytes()).hexdigest()
        specs = [("repaired", "opening-repair-training.json", "model.pt")]
        if not args.warmstart_only:
            specs.append(("rl", "opening-repair-rl.json", "rl.pt"))
        for tag, receipt_name, model_name in specs:
            train = json.loads((args.reports / receipt_name).read_text())
            validate_splits(boards, train)
            if tag == "rl" and train["warmstart_weights_sha256"] != registry["repaired"]:
                parser.error("The RL checkpoint was trained from different warmstart weights")
            stamp = train["model_weights_sha256"]
            model_path = args.runs / "opening-repair" / model_name
            repaired_model(model_path, stamp)
            registry[tag] = stamp
            arm_identity = hashlib.sha256(
                json.dumps([identity, tag, stamp, model_source]).encode()
            ).hexdigest()
            candidates[tag] = (model_path, stamp, arm_identity)
    cache.mkdir(parents=True, exist_ok=True)
    jobs = list(product(boards, range(4)))
    function = partial(
        assignment,
        seed=args.seed,
        cache=cache,
        identity=identity,
        legacy_path=legacy_path,
        legacy_weights=old,
        candidates=candidates,
    )
    if args.workers == 1:
        torch.set_num_threads(1)
        rows = list(map(function, jobs))
    else:
        with (
            _single_thread_environment(),
            ProcessPoolExecutor(
                max_workers=min(len(jobs), args.workers), initializer=_configure_worker
            ) as pool,
        ):
            pending = [pool.submit(function, job) for job in jobs]
            rows = []
            for i, future in enumerate(as_completed(pending), start=1):
                rows.append(future.result())
                print(f"Completed {i}/{len(jobs)} assignments", flush=True)
    if args.controls_only or args.warmstart_only:
        return
    rows.sort(key=lambda r: (r["board"], r["focal"]))
    ports = {
        board: board_production(new_match(board, 0, "heuristics").view.board).ports
        for board in boards
    }
    for row in rows:
        for arm in ARMS:
            row[arm]["first_site_at_port"] = row[arm]["sites"][0] in ports[row["board"]]
    receipt = {
        "protocol": "Three stock v8 opponents; only the two focal settlements vary. V8 plays all roads and later moves, with no domestic offers. Chance matched within board and seat. All games reached a winner.",
        "policy": PlannerPolicy.identity,
        "boards": boards,
        "seed": args.seed,
        "resources": list(RESOURCES),
        "resource_metric": "Gross expected resource cards per 36 fair rolls from the two settlements before robber and bank effects.",
        "runtime": runtime,
        "control_source_sha256": sources,
        "candidate_source_sha256": model_source,
        "weights_sha256": registry,
        "summary": summarize(rows),
        "assignments": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
    print(json.dumps(receipt["summary"]))


if __name__ == "__main__":
    main()
