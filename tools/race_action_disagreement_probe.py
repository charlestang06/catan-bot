"""Label exact raw-versus-short-search disagreements on split corrected boards."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean

import numpy as np

from colonist_rl import race_action_effects as effects
from colonist_rl import race_action_effects_fit as benchmarks
from colonist_rl.adapters.observation_io import observation_to_dict
from colonist_rl.catanatron_topology import topology_shim_sha256
from colonist_rl.contracts import Action, Observation
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.public_turn_planner import PublicTurnPlannerPolicy
from colonist_rl.race_action_effects import BUY, END, TRADE, candidate_indices, rank_metrics
from colonist_rl.race_ssl import _geometry_recipes, post_roll_decision, public_forecast_view
from colonist_rl.simulator import corrected_game
from colonist_rl.turn_win_search import search_turn_win
from tools.race_action_effects_study import digest, write_json

MAX_CASES_PER_SLATE = 2
REPLICATES = 4
EPSILON = 1e-12
METRICS = ("utility", "own_point", "own_feasible", "rival_point", "rival_win", "own_win")


def board_jobs() -> tuple[tuple[str, int, int], ...]:
    return tuple(
        (role, board, board % 4)
        for role, boards in (
            ("train", range(169130000, 169130016)),
            ("holdout", range(169130100, 169130112)),
        )
        for board in boards
    )


@dataclass(frozen=True)
class RootSelection:
    status: str
    raw_index: int
    nominees: tuple[int, ...] = ()
    indices: tuple[int, ...] = ()
    short_scores: tuple[float, ...] = ()
    short_index: int | None = None
    proof_status: str | None = None


def inspect_root(view: Observation, raw_action: Action) -> RootSelection:
    """Nominate and compare exact actions using the focal public observation."""
    view = public_forecast_view(view)
    if not post_roll_decision(view):
        raise ValueError("need an exact focal post-roll decision")
    raw_index = next(i for i, action in enumerate(view.legal_actions) if action is raw_action)
    nominees = candidate_indices(view)
    if nominees is None:
        return RootSelection("no_nominee", raw_index)
    if not _geometry_recipes(view, view.player_id):
        return RootSelection("no_point_geometry", raw_index, nominees)

    estimates = benchmarks._public_probe(view, nominees, centered=False)
    plausible = tuple(
        (i, float(e[0]))
        for i, e in zip(nominees, estimates, strict=True)
        if view.legal_actions[i].kind != TRADE or e[0] > EPSILON
    )
    indices, scores = zip(*plausible, strict=True)
    if len(indices) < 2 or not any(
        score > EPSILON for i, score in plausible if view.legal_actions[i].kind in (END, TRADE)
    ):
        return RootSelection("no_public_build_route", raw_index, nominees, indices, scores)

    winner = search_turn_win(view)
    if winner.proof is not None:
        return RootSelection(
            "known_finish", raw_index, nominees, indices, scores, None, winner.status
        )
    if winner.status == "budget":
        return RootSelection(
            "win_proof_budget", raw_index, nominees, indices, scores, None, winner.status
        )

    best = max(range(len(scores)), key=scores.__getitem__)
    short_index = indices[best]
    if raw_index not in indices:
        status = "off_slate"
    elif scores[best] - scores[indices.index(raw_index)] > EPSILON:
        status = "disagreement"
    else:
        status = "agreement"
        short_index = raw_index  # Retain raw whenever its public score shares the maximum.
    return RootSelection(status, raw_index, nominees, indices, scores, short_index, winner.status)


def capture_board(board: int, seat: int) -> dict:
    env = corrected_game()
    view = env.reset(seed=board)
    raw = PublicTurnPlannerPolicy()
    rivals = {i: HeuristicPolicy(board + 31 + i) for i in range(len(view.players)) if i != seat}
    source: Counter = Counter()
    raw_by_status: dict[str, Counter] = {}
    case_slates: Counter = Counter()
    off_slate = []
    focal_turns = set()
    selected_turns = set()
    checkpoints = []

    while True:
        view = public_forecast_view(view)
        action = raw.act(view) if view.player_id == seat else rivals[view.player_id].act(view)
        if view.player_id == seat and post_roll_decision(view):
            source["focal_post_roll"] += 1
            turn = view.context.turn_number
            focal_turns.add(turn)
            menu_kinds = {a.kind for a in view.legal_actions}
            source["legal_trade"] += TRADE in menu_kinds
            source["legal_buy"] += BUY in menu_kinds
            source["legal_trade_and_buy"] += {TRADE, BUY} <= menu_kinds
            selection = inspect_root(view, action)
            nominees = tuple(view.legal_actions[i].kind for i in selection.nominees)
            source["useful_trade"] += TRADE in nominees
            source["both_nominated"] += {TRADE, BUY} <= set(nominees)
            source[selection.status] += 1
            raw_by_status.setdefault(selection.status, Counter())[action.kind] += 1

            kinds = tuple(view.legal_actions[i].kind for i in selection.indices)
            if selection.status in ("agreement", "off_slate", "disagreement"):
                source["plausible_trade"] += TRADE in kinds
                source["plausible_buy"] += BUY in kinds
                source["plausible_triad"] += len(kinds) == 3
            if selection.status == "off_slate":
                off_slate.append(
                    {
                        "turn": turn,
                        "version": view.context.version,
                        "raw_kind_nominated": action.kind in kinds,
                        "raw_action": asdict(action),
                        "short_action": asdict(view.legal_actions[selection.short_index]),
                        "slate": tuple(asdict(view.legal_actions[i]) for i in selection.indices),
                        **asdict(selection),
                    }
                )
            if selection.status == "disagreement":
                if turn in selected_turns:
                    source["same_turn_disagreement"] += 1
                elif case_slates[kinds] >= MAX_CASES_PER_SLATE:
                    source["slate_quota_disagreement"] += 1
                else:
                    checkpoints.append((deepcopy(env), view, selection, kinds))
                    selected_turns.add(turn)
                    case_slates[kinds] += 1
        result = env.step(action)
        if result.terminated or result.truncated:
            break
        view = result.observation

    # All source selection is finished before the first alternative continuation runs.
    cases = []
    for checkpoint, root, selection, kinds in checkpoints:
        seeds = tuple(effects._key(board, root.context.version, r) for r in range(REPLICATES))
        outcomes = tuple(
            tuple(
                asdict(outcome)
                for outcome in effects.paired_outcomes(checkpoint, root, selection.indices, seed)
            )
            for seed in seeds
        )
        cases.append(
            {
                "turn": root.context.turn_number,
                "version": root.context.version,
                "observation": observation_to_dict(root),
                "kinds": kinds,
                "seeds": seeds,
                "outcomes": outcomes,
                **asdict(selection),
            }
        )
    return {
        "board": board,
        "seat": seat,
        "decisions": env.version,
        "source_game_finished": result.terminated,
        "source": {**source, "focal_post_roll_turns": len(focal_turns)},
        "raw_by_status": raw_by_status,
        "off_slate": off_slate,
        "cases": cases,
    }


def _label(outcome: dict, metric: str) -> float:
    if metric == "utility":
        return outcome["own_feasible"] - 0.5 * outcome["rival_point"] - outcome["rival_win"]
    return float(outcome[metric])


def _observed(replicates, metric: str) -> tuple[float, ...]:
    return tuple(mean(_label(outcome, metric) for outcome in root) for root in zip(*replicates))


def fit_kind_means(packets) -> dict:
    by_kind = {kind: [] for kind in (TRADE, BUY)}
    counts: Counter = Counter()
    for packet in packets:
        per_board = {kind: [] for kind in by_kind}
        for case in packet["cases"]:
            scores = _observed(case["outcomes"], "utility")
            for kind, score in zip(case["kinds"][1:], scores[1:], strict=True):
                per_board[kind].append(score - scores[0])
        for kind, effects_for_kind in per_board.items():
            if effects_for_kind:
                by_kind[kind].append(mean(effects_for_kind))
                counts[kind] += len(effects_for_kind)
    return {
        kind: {
            "cases": counts[kind],
            "boards": len(values),
            "mean": mean(values) if values else None,
        }
        for kind, values in by_kind.items()
    }


def score_case(case: dict, training: dict) -> dict:
    kinds = case["kinds"]
    raw = case["indices"].index(case["raw_index"])
    short = case["indices"].index(case["short_index"])
    labels = {metric: _observed(case["outcomes"], metric) for metric in METRICS}
    predictions = {
        "raw": tuple(float(i == raw) for i in range(len(kinds))),
        "short_search": case["short_scores"],
    }
    prior = tuple(training[kind]["mean"] for kind in kinds[1:])
    if all(value is not None for value in prior):
        predictions["train_kind_means"] = (0.0, *prior)

    methods = {}
    for method, scores in predictions.items():
        choice = max(range(len(scores)), key=scores.__getitem__)
        methods[method] = {
            "action": kinds[choice],
            "exact_index": case["indices"][choice],
            "predictions": scores,
            **{
                metric: {
                    **rank_metrics(values, scores),
                    "selected_rate": values[choice],
                    "gain_vs_raw": values[choice] - values[raw],
                }
                for metric, values in labels.items()
            },
        }
    if methods["short_search"]["exact_index"] != case["short_index"]:
        raise ValueError("stored short-search decision did not match the stored scores")

    # An alternative chosen on two sampled futures is scored on the other two.
    split = {}
    for metric in ("utility", "own_point"):
        first = _observed(case["outcomes"][::2], metric)
        second = _observed(case["outcomes"][1::2], metric)
        first_best = max(range(len(kinds)), key=lambda i: (first[i], i == raw))
        second_best = max(range(len(kinds)), key=lambda i: (second[i], i == raw))
        split[metric] = mean((second[first_best] - second[raw], first[second_best] - first[raw]))

    return {
        "turn": case.get("turn"),
        "version": case.get("version"),
        "kinds": kinds,
        "raw_kind": kinds[raw],
        "short_kind": kinds[short],
        "labels": labels,
        "split_half_oracle_gain_vs_raw": split,
        "methods": methods,
    }


def _direction(values) -> list[int]:
    return [
        sum(v > EPSILON for v in values),
        sum(abs(v) <= EPSILON for v in values),
        sum(v < -EPSILON for v in values),
    ]


def _bootstrap(values) -> list[float]:
    rng = np.random.default_rng(169130)
    draws = rng.choice(values, size=(4_000, len(values))).mean(axis=1)
    return np.quantile(draws, (0.025, 0.975)).tolist()


def _summarize(scored: dict, *, triads_only: bool = False) -> dict:
    boards = {
        board: subset
        for board, cases in scored.items()
        if (subset := [c for c in cases if not triads_only or len(c["kinds"]) == 3])
    }
    all_cases = [case for cases in boards.values() for case in cases]
    if not all_cases:
        return {"boards": 0, "cases": 0}

    methods = {}
    for method in ("raw", "short_search", "train_kind_means"):
        rows = {
            board: subset
            for board, cases in boards.items()
            if (subset := [c["methods"][method] for c in cases if method in c["methods"]])
        }
        if not rows:
            continue
        cases = [case for selected in rows.values() for case in selected]
        method_metrics = {}
        for metric in METRICS:
            board_gain = [
                mean(c[metric]["gain_vs_raw"] for c in subset) for subset in rows.values()
            ]
            method_metrics[metric] = {
                "regret": mean(
                    mean(c[metric]["regret"] for c in subset) for subset in rows.values()
                ),
                "selected_rate": mean(
                    mean(c[metric]["selected_rate"] for c in subset) for subset in rows.values()
                ),
                "gain_vs_raw": mean(board_gain),
                "gain_vs_raw_board_bootstrap_95": _bootstrap(board_gain),
                "case_gain_tie_loss": _direction([c[metric]["gain_vs_raw"] for c in cases]),
                "pair_credit": sum(c[metric]["pair_credit"] for c in cases),
                "ordered_pairs": sum(c[metric]["ordered_pairs"] for c in cases),
            }
        methods[method] = {
            "boards": len(rows),
            "cases": len(cases),
            "action_counts": Counter(c["action"] for c in cases),
            "metrics": method_metrics,
        }

    return {
        "boards": len(boards),
        "cases": len(all_cases),
        "slates": Counter("/".join(c["kinds"]) for c in all_cases),
        "directions": Counter(c["raw_kind"] + " -> " + c["short_kind"] for c in all_cases),
        "branch_futures": sum(len(c["kinds"]) * REPLICATES for c in all_cases),
        "methods": methods,
        "split_half_oracle_gain_vs_raw": {
            metric: mean(
                mean(c["split_half_oracle_gain_vs_raw"][metric] for c in cases)
                for cases in boards.values()
            )
            for metric in ("utility", "own_point")
        },
    }


def _capture_job(job: tuple[Path, str, int, int]) -> dict:
    out, role, board, seat = job
    packet = capture_board(board, seat)
    path = out / role / f"{board}.json"
    write_json(path, packet)
    return packet


def _capture_split(pool: ProcessPoolExecutor, out: Path, role: str) -> list[dict]:
    (out / role).mkdir()
    packets = []
    jobs = [(out, split, board, seat) for split, board, seat in board_jobs() if split == role]
    for packet in pool.map(_capture_job, jobs):
        packets.append(packet)
        print(
            f"{role} {len(packets)}/{len(jobs)} board={packet['board']} "
            f"cases={len(packet['cases'])} off_slate={len(packet['off_slate'])}",
            flush=True,
        )
    return packets


def _summarize_source(out: Path, role: str, packets: list[dict]) -> dict:
    source = Counter()
    off_slate = Counter()
    raw_by_status: dict[str, Counter] = {}
    exact_pairs = Counter()
    for packet in packets:
        source.update(packet["source"])
        for status, counts in packet["raw_by_status"].items():
            raw_by_status.setdefault(status, Counter()).update(counts)
        for row in packet["off_slate"]:
            raw_kind = row["raw_action"]["kind"]
            short_kind = row["short_action"]["kind"]
            off_slate[
                "same_kind_different_exact_action"
                if row["raw_kind_nominated"]
                else "raw_kind_absent"
            ] += 1
            exact_pairs[raw_kind + " -> " + short_kind] += 1
    return {
        "assigned_boards": len(packets),
        "source_games_finished": sum(p["source_game_finished"] for p in packets),
        "boards_with_cases": sum(bool(p["cases"]) for p in packets),
        "boards_with_triads": sum(any(len(c["indices"]) == 3 for c in p["cases"]) for p in packets),
        "counts": source,
        "raw_by_status": raw_by_status,
        "off_slate_types": off_slate,
        "off_slate_raw_to_short_kinds": exact_pairs,
        "packets": {str(p["board"]): digest(out / role / f"{p['board']}.json") for p in packets},
    }


def run(out: Path, workers: int) -> None:
    out.mkdir(parents=True, exist_ok=False)
    write_json(
        out / "manifest.json",
        {
            "jobs": board_jobs(),
            "replicates": REPLICATES,
            "workers": workers,
            "max_cases_per_slate_per_board": MAX_CASES_PER_SLATE,
            "corrected_backend": corrected_game().backend_version,
            "topology_shim_sha256": topology_shim_sha256(),
            "source_sha256": {
                p.name: digest(p)
                for p in (
                    Path(__file__),
                    Path(effects.__file__),
                    Path(benchmarks.__file__),
                )
            },
            "public_probe_dice": benchmarks._PROBE_DICE,
            "python": sys.version,
        },
    )
    with ProcessPoolExecutor(max_workers=workers) as pool:
        train = _capture_split(pool, out, "train")
        training = fit_kind_means(train)
        write_json(out / "train-kind-means.json", training)
        holdout = _capture_split(pool, out, "holdout")

    result = {"manifest_sha256": digest(out / "manifest.json"), "train_kind_means": training}
    for role, packets in (("train", train), ("holdout", holdout)):
        scored = {
            packet["board"]: [score_case(case, training) for case in packet["cases"]]
            for packet in packets
        }
        result[role] = {
            "source": _summarize_source(out, role, packets),
            "all_slates": _summarize(scored),
            "complete_triads": _summarize(scored, triads_only=True),
        }
        write_json(out / f"{role}-scores.json", scored)
    write_json(out / "summary.json", result)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/follow-up-wave/effects"))
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    run(args.out, args.workers)


if __name__ == "__main__":
    main()
