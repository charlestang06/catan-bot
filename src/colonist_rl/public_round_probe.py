"""Fixed-seed raw TRAIN capture and outcome-blind public round-option audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import numpy as np

from .adapters.observation_io import observation_to_dict, view_from_dict
from .evaluation import CandidatePublicStep, evaluate_blocks
from .experiment_cli import _source_tree_sha256
from .paired_gameplay import _PlannedPolicyAdapter
from .public_round_forecast import PublicRoundOptionPolicy
from .public_turn_planner import PublicTurnPlannerPolicy

TRAIN_SEEDS = tuple(range(138380000, 138380008))
_MAX_GAME_STEPS = 20_000
_WALL_SECONDS = 1_800


def _digest(path: Path) -> str:
    hash_value = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hash_value.update(chunk)
    return hash_value.hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")


def _line(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def public_end_record(board_seed: int, step: CandidatePublicStep) -> dict | None:
    """Keep every executed raw END with a bank menu and full public before view."""
    before = step.before
    if (
        step.action.kind != "END_TURN"
        or not any(action is step.action for action in before.legal_actions)
        or not any(action.kind == "MARITIME_TRADE" for action in before.legal_actions)
    ):
        return None
    return {
        "board_seed": board_seed,
        "seat": before.player_id,
        "turn_number": before.context.turn_number,
        "version": before.context.version,
        "selected_action": asdict(step.action),
        "before": observation_to_dict(before),
    }


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = (len(ordered) - 1) * 0.95
    low = int(rank)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (
        rank - low
    )


def analyze_capture_records(records: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """Replay frozen wrappers on public raw END views, without game outcomes."""
    policies: dict[tuple[int, int], tuple[PublicRoundOptionPolicy, PublicRoundOptionPolicy]] = {}
    audit = []
    selection = []
    timing = []
    changes = []
    replay_mismatches = 0
    root_identity_errors = 0
    search_work_mismatches = 0
    selected_trades_by_turn = defaultdict(int)
    status_counts = defaultdict(int)
    for capture_index, record in enumerate(records):
        view = view_from_dict(record["before"])
        game = (record["board_seed"], record["seat"])
        if game not in policies:
            policies[game] = (
                PublicRoundOptionPolicy(PublicTurnPlannerPolicy(), mode="static"),
                PublicRoundOptionPolicy(PublicTurnPlannerPolicy(), mode="forecast"),
            )
        static, forecast = policies[game]
        raw_plan = PublicTurnPlannerPolicy().plan(view)
        static_plan = static.plan(view)
        forecast_plan = forecast.plan(view)
        if (
            asdict(raw_plan.first_action) != record["selected_action"]
            or raw_plan.first_action.kind != "END_TURN"
        ):
            replay_mismatches += 1
        if any(
            plan.first_action is not view.legal_actions[plan.root_index]
            for plan in (raw_plan, static_plan, forecast_plan)
        ):
            root_identity_errors += 1
        if any(
            (plan.nodes, plan.geometry_visits, plan.search_diagnostics)
            != (raw_plan.nodes, raw_plan.geometry_visits, raw_plan.search_diagnostics)
            for plan in (static_plan, forecast_plan)
        ):
            search_work_mismatches += 1
        static_diag = static.last_diagnostics
        forecast_diag = forecast.last_diagnostics
        status_counts[forecast_diag["status"]] += 1
        eligible = bool(forecast_diag["candidate_root_indices"])
        if eligible:
            timing.append(forecast_diag["wrapper_time_ns"] / 1_000_000)
        changed = static_plan.root_index != forecast_plan.root_index
        if changed:
            changes.append(record["board_seed"])
        if forecast_plan.reason == "public_round_forecast_trade":
            selected_trades_by_turn[(
                record["board_seed"], record["seat"], record["turn_number"]
            )] += 1
        detail = {
            "capture_index": capture_index,
            "board_seed": record["board_seed"],
            "seat": record["seat"],
            "turn_number": record["turn_number"],
            "version": record["version"],
            "eligible": eligible,
            "raw_root_index": raw_plan.root_index,
            "static_root_index": static_plan.root_index,
            "forecast_root_index": forecast_plan.root_index,
            "static_action": asdict(static_plan.first_action),
            "forecast_action": asdict(forecast_plan.first_action),
            "static_diagnostics": static_diag,
            "forecast_diagnostics": forecast_diag,
            "changed": changed,
        }
        audit.append(detail)
        if changed and len(selection) < 12:
            selection.append({
                **detail,
                "before": record["before"],
            })
    max_trades_in_turn = max(selected_trades_by_turn.values(), default=0)
    mechanical = {
        "capture_count": len(records),
        "eligible_count": sum(row["eligible"] for row in audit),
        "forecast_vs_static_changes": len(changes),
        "changed_board_count": len(set(changes)),
        "forecast_status_counts": dict(sorted(status_counts.items())),
        "replay_mismatches": replay_mismatches,
        "root_identity_errors": root_identity_errors,
        "search_work_mismatches": search_work_mismatches,
        "max_anticipatory_trades_per_turn": max_trades_in_turn,
        "eligible_incremental_p95_ms": _p95(timing),
        "yield_gate_pass": len(changes) >= 8 and len(set(changes)) >= 4,
        "identity_loop_latency_gate_pass": (
            replay_mismatches == 0
            and root_identity_errors == 0
            and search_work_mismatches == 0
            and max_trades_in_turn <= 1
            and bool(timing)
            and _p95(timing) <= 25
        ),
    }
    return audit, selection, mechanical


def collect_train_probe(output_dir: Path) -> dict:
    """Run only the frozen raw TRAIN cohort; make the screen gate explicit."""
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=False)
    source_before = _source_tree_sha256()
    protocol_path = Path(__file__).resolve().parents[2] / "docs" / (
        "public-one-round-resourcewise-v3-protocol-2026-11-06.md"
    )
    manifest = {
        "role": "train_probe_v3",
        "calculation": "resourcewise_exact_ordered_11pow4_v3",
        "board_seeds": list(TRAIN_SEEDS),
        "focal_seats": [0, 1, 2, 3],
        "focal_policy": "raw_public_planner",
        "opponent_lineup": ["heuristic"] * 3,
        "no_offers": True,
        "max_game_steps": _MAX_GAME_STEPS,
        "wall_seconds": _WALL_SECONDS,
        "source_sha256": source_before,
        "protocol_sha256": _digest(protocol_path),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
    }
    _write_json(root / "probe-manifest.json", manifest)
    captures = []
    game_rows = []
    board_reports = []
    deadline = time.monotonic() + _WALL_SECONDS
    with (root / "raw-before.jsonl").open("w") as before_out, (
        root / "games.jsonl"
    ).open("w") as games_out:
        for board_seed in TRAIN_SEEDS:
            adapter = _PlannedPolicyAdapter(PublicTurnPlannerPolicy(), board_seed)

            def on_step(step: CandidatePublicStep, seed: int = board_seed) -> None:
                row = public_end_record(seed, step)
                if row is not None:
                    captures.append(row)
                    before_out.write(_line(row))
                    before_out.flush()

            def on_game(row: dict) -> None:
                game_rows.append(row)
                games_out.write(_line(row))
                games_out.flush()

            result = evaluate_blocks(
                adapter,
                board_seeds=[board_seed],
                candidate="graph",
                baseline="heuristic",
                opponent_lineup=("heuristic",) * 3,
                max_game_steps=_MAX_GAME_STEPS,
                deterministic=True,
                deadline=deadline,
                no_offers=True,
                on_game_end=on_game,
                on_candidate_step=on_step,
            )
            board_reports.append({
                "board_seed": board_seed,
                "status": result["status"],
                "games": result["games"],
                "resolved_games": result["resolved_games"],
                "unresolved_games": result["unresolved_games"],
            })
            if result["status"] != "complete":
                break
    audit, selection, mechanical = analyze_capture_records(captures)
    with (root / "decision-audit.jsonl").open("w") as target:
        target.writelines(_line(row) for row in audit)
    _write_json(root / "selection-first12-root-only.json", selection)
    source_after = _source_tree_sha256()
    all_resolved = (
        len(board_reports) == len(TRAIN_SEEDS)
        and all(
            row["status"] == "complete" and row["games"] == 4
            and row["resolved_games"] == 4 and row["unresolved_games"] == 0
            for row in board_reports
        )
        and len(game_rows) == 4 * len(TRAIN_SEEDS)
    )
    summary = {
        "role": "train_probe_v3",
        "board_reports": board_reports,
        "all_games_resolved": all_resolved,
        "source_before_sha256": source_before,
        "source_after_sha256": source_after,
        "source_unchanged": source_before == source_after,
        "mechanical": mechanical,
        "mechanical_gate_pass": (
            all_resolved and source_before == source_after
            and mechanical["yield_gate_pass"]
            and mechanical["identity_loop_latency_gate_pass"]
        ),
        "choice_blind_review_gate_pending": True,
    }
    summary["artifact_sha256"] = {
        name: _digest(root / name)
        for name in (
            "probe-manifest.json", "raw-before.jsonl", "games.jsonl",
            "decision-audit.jsonl", "selection-first12-root-only.json",
        )
    }
    _write_json(root / "probe-summary.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    summary = collect_train_probe(args.output_dir)
    print(json.dumps({
        "output_dir": str(args.output_dir.resolve()),
        "mechanical_gate_pass": summary["mechanical_gate_pass"],
        "mechanical": summary["mechanical"],
    }, sort_keys=True))
    return 0 if summary["all_games_resolved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
