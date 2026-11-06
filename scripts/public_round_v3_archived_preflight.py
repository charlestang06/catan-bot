"""Read-only exact parity and engineering speed preflight on public before views.

Only the raw-before.jsonl member is read from each archived TRAIN capture.
Archived outcomes, decision audits and review packets are outside this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tarfile
import types
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.experiment_cli import _source_tree_sha256
from colonist_rl.public_round_forecast import (
    PublicRoundOptionPolicy,
    _ordered_roll_sequences,
    _public_roll_demands,
    public_bank_bounds,
    resourcewise_point_affordability_masses,
)
from colonist_rl.public_turn_planner import (
    PublicTurnPlannerPolicy,
    _Geometry,
    _initial_projection,
    _root_transition,
    _score,
    _Work,
)

REPO = Path(__file__).resolve().parents[1]
ARCHIVES = (
    (
        "v1",
        "ca0870e",
        "runs/public-round-forecast-2026-11-06/train-probe/train-probe-evidence.tar.gz",
        "7e845999416af1a66f496b76d95825249555ebaf2d9a46863327a9171101cc4d",
    ),
    (
        "v2",
        "e7d4a7b",
        "runs/public-round-throughput-v2-2026-11-06/train-probe/train-probe-evidence.tar.gz",
        "ad213ec57a50da968ac89a9699472372580eb48c709c8de080e82961119e1402",
    ),
)


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = 0.95 * (len(ordered) - 1)
    low = int(position)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (
        position - low
    )


def _load_public_before(path: Path, expected_archive_sha: str) -> tuple[list[dict], dict]:
    archive_bytes = path.read_bytes()
    archive_sha = _digest(archive_bytes)
    if archive_sha != expected_archive_sha:
        raise ValueError(f"archived source digest changed: {path}")
    with tarfile.open(path, "r:gz") as archive:
        member = archive.getmember("raw-before.jsonl")
        if not member.isfile():
            raise ValueError("raw-before.jsonl is not a regular file")
        source = archive.extractfile(member)
        if source is None:
            raise ValueError("raw-before.jsonl is unreadable")
        public_bytes = source.read()
    return [json.loads(line) for line in public_bytes.splitlines()], {
        "archive_sha256": archive_sha,
        "public_before_sha256": _digest(public_bytes),
        "public_before_bytes": len(public_bytes),
    }


def _frozen_module(commit: str, label: str) -> types.ModuleType:
    source = subprocess.check_output(
        ["git", "show", f"{commit}:src/colonist_rl/public_round_forecast.py"],
        cwd=REPO,
    )
    module = types.ModuleType(f"colonist_rl._frozen_forecast_{label}")
    module.__package__ = "colonist_rl"
    sys.modules[module.__name__] = module
    # These fixed local Git commits are the already audited reference sources.
    exec(compile(source, f"{commit}:public_round_forecast.py", "exec"), module.__dict__)  # noqa: S102
    return module


def _without_time(diagnostics: dict) -> dict:
    return {key: value for key, value in diagnostics.items() if key != "wrapper_time_ns"}


def _replay(
    records: list[dict], reference: types.ModuleType, *, check: bool
) -> tuple[dict, list[float], list[float]]:
    policies = {}
    errors: list[dict] = []
    old_times: list[float] = []
    new_times: list[float] = []
    eligible_count = 0
    for index, record in enumerate(records):
        view = view_from_dict(record["before"])
        game = (record["board_seed"], record["seat"])
        if game not in policies:
            policies[game] = (
                reference.PublicRoundOptionPolicy(
                    PublicTurnPlannerPolicy(), mode="forecast"
                ),
                PublicRoundOptionPolicy(PublicTurnPlannerPolicy(), mode="forecast"),
            )
        old_policy, new_policy = policies[game]
        raw = PublicTurnPlannerPolicy().plan(view) if check else None
        if index % 2:
            new = new_policy.plan(view)
            old = old_policy.plan(view)
        else:
            old = old_policy.plan(view)
            new = new_policy.plan(view)
        old_diag = old_policy.last_diagnostics
        new_diag = new_policy.last_diagnostics
        old_eligible = bool(old_diag["candidate_root_indices"])
        new_eligible = bool(new_diag["candidate_root_indices"])
        if old_eligible:
            old_times.append(old_diag["wrapper_time_ns"] / 1_000_000)
        if new_eligible:
            new_times.append(new_diag["wrapper_time_ns"] / 1_000_000)
        eligible_count += new_eligible
        if not check:
            continue
        problems = []
        if raw is None or json.dumps(asdict(raw.first_action), sort_keys=True) != json.dumps(
            record["selected_action"], sort_keys=True
        ):
            problems.append("raw_replay")
        if asdict(old) != asdict(new):
            problems.append("plan")
        if _without_time(old_diag) != _without_time(new_diag):
            problems.append("diagnostics")
        if old_eligible != new_eligible:
            problems.append("eligibility")
        for name, plan in (("old", old), ("new", new)):
            if plan.first_action is not view.legal_actions[plan.root_index]:
                problems.append(f"{name}_action_identity")
            if raw is not None and (
                plan.nodes,
                plan.geometry_visits,
                plan.search_diagnostics,
            ) != (raw.nodes, raw.geometry_visits, raw.search_diagnostics):
                problems.append(f"{name}_search_work")
        if problems:
            errors.append({"capture_index": index, "game": game, "problems": problems})
    return {"capture_count": len(records), "eligible_count": eligible_count,
            "mismatch_count": len(errors), "mismatches": errors}, old_times, new_times


def _project_scenarios(view) -> tuple[object, list, dict]:
    t0 = perf_counter_ns()
    parent = PublicTurnPlannerPolicy()
    raw = parent.plan(view)
    t1 = perf_counter_ns()
    work = _Work(parent.config)
    initial = _initial_projection(view)
    lower, upper = public_bank_bounds(view, initial)
    geometry = _Geometry(view, work)
    initial_shape = geometry.describe(initial)
    scenarios = []
    roots = [
        (index, action) for index, action in enumerate(view.legal_actions)
        if action.kind in ("END_TURN", "MARITIME_TRADE")
    ]
    for _, action in roots:
        projected = _root_transition(view, initial, action, initial_shape)
        if projected is None:
            raise ValueError("archived root projection changed")
        shape = geometry.describe(projected)
        _score(view, projected, shape)
        delta = tuple(give - receive for give, receive in zip(action.give, action.receive))
        scenarios.extend((
            (projected, shape, tuple(lower[i] + delta[i] for i in range(5))),
            (projected, shape, tuple(upper[i] + delta[i] for i in range(5))),
        ))
    t2 = perf_counter_ns()
    if raw.first_action.kind != "END_TURN":
        raise ValueError("selected stage view no longer has raw END")
    return view, scenarios, {
        "root_count": len(roots),
        "scenario_count": len(scenarios),
        "parent_ms": (t1 - t0) / 1_000_000,
        "projection_geometry_static_ms": (t2 - t1) / 1_000_000,
    }


def _timed_resourcewise(view, scenarios) -> tuple[tuple[int, ...], dict]:
    """Instrument a literal diagnostic copy; assert equality to source output."""
    from colonist_rl.consequences import PUBLIC_BUILD_COSTS

    t0 = perf_counter_ns()
    city_enabled = np.asarray(
        [state.cities_left > 0 and bool(shape.cities) for state, shape, _ in scenarios],
        dtype=np.bool_,
    )
    settlement_enabled = np.asarray(
        [state.settlements_left > 0 and bool(shape.sites) for state, shape, _ in scenarios],
        dtype=np.bool_,
    )
    rolls, weights = _ordered_roll_sequences()
    demands = np.asarray(
        _public_roll_demands(
            view.board, scenarios[0][0].buildings, view.robber_tile, view.player_id
        ),
        dtype=np.int16,
    )
    ordered_demands = demands[rolls]
    hand = np.asarray([state.hand for state, _, _ in scenarios], dtype=np.int16)
    bank = np.asarray([endpoint for _, _, endpoint in scenarios], dtype=np.int16)
    city_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_CITY"], dtype=np.int16)
    settlement_cost = np.asarray(PUBLIC_BUILD_COSTS["BUILD_SETTLEMENT"], dtype=np.int16)
    city_possible = np.broadcast_to(city_enabled[:, None], (len(scenarios), len(weights))).copy()
    settlement_possible = np.broadcast_to(
        settlement_enabled[:, None], (len(scenarios), len(weights))
    ).copy()
    t1 = perf_counter_ns()
    trajectory_ns = 0
    assembly_ns = 0
    for resource in range(5):
        start = perf_counter_ns()
        unique_stock, scenario_stock_index = np.unique(bank[:, resource], return_inverse=True)
        stock = np.broadcast_to(
            unique_stock[:, None], (len(unique_stock), len(weights))
        ).copy()
        own_production = np.zeros_like(stock)
        for turn in range(4):
            total = ordered_demands[turn, :, 0, resource][None, :]
            own = ordered_demands[turn, :, 1, resource][None, :]
            paid = stock >= total
            stock -= np.where(paid, total, 0)
            own_production += np.where(paid, own, 0)
        trajectory_ns += perf_counter_ns() - start
        start = perf_counter_ns()
        production = own_production[scenario_stock_index]
        city_missing = np.maximum(city_cost[resource] - hand[:, resource], 0)
        settlement_missing = np.maximum(settlement_cost[resource] - hand[:, resource], 0)
        city_possible &= production >= city_missing[:, None]
        settlement_possible &= production >= settlement_missing[:, None]
        assembly_ns += perf_counter_ns() - start
    start = perf_counter_ns()
    masses = tuple(int(v) for v in (city_possible | settlement_possible).astype(np.int64) @ weights)
    reduction_ns = perf_counter_ns() - start
    return masses, {
        "array_setup_ms": (t1 - t0) / 1_000_000,
        "resource_trajectories_ms": trajectory_ns / 1_000_000,
        "endpoint_assembly_ms": assembly_ns / 1_000_000,
        "weighted_reduction_ms": reduction_ns / 1_000_000,
    }


def _stage_profile(records: list[dict]) -> list[dict]:
    rows = []
    for capture_index in (8, 27):
        view = view_from_dict(records[capture_index]["before"])
        samples = []
        for _ in range(10):
            view, scenarios, stages = _project_scenarios(view)
            begin = perf_counter_ns()
            exact = resourcewise_point_affordability_masses(view, scenarios)
            stages["source_mass_ms"] = (perf_counter_ns() - begin) / 1_000_000
            diagnostic, detail = _timed_resourcewise(view, scenarios)
            if diagnostic != exact:
                raise ValueError("instrumented diagnostic differs from exact source")
            samples.append({**stages, **detail})
        rows.append({
            "capture_index": capture_index,
            "board_seed": records[capture_index]["board_seed"],
            "seat": records[capture_index]["seat"],
            "root_count": samples[0]["root_count"],
            "scenario_count": samples[0]["scenario_count"],
            "median_stage_ms": {
                key: median(sample[key] for sample in samples)
                for key in (
                    "parent_ms", "projection_geometry_static_ms", "source_mass_ms",
                    "array_setup_ms", "resource_trajectories_ms",
                    "endpoint_assembly_ms", "weighted_reduction_ms",
                )
            },
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = {
        "role": "read_only_archived_public_v3_parity_speed_preflight",
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
        ).strip(),
        "source_tree_sha256": _source_tree_sha256(),
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "archived_outcomes_read": False,
        "archived_review_read": False,
        "engineering_stop_threshold_ms": 27.0,
        "archives": {},
    }
    loaded = {}
    references = {}
    for label, commit, relative_path, archive_sha in ARCHIVES:
        records, source_info = _load_public_before(REPO / relative_path, archive_sha)
        reference = _frozen_module(commit, label)
        parity, _, _ = _replay(records, reference, check=True)
        result["archives"][label] = {
            "frozen_source_commit": commit,
            **source_info,
            "parity": parity,
        }
        loaded[label] = records
        references[label] = reference
    exact_pass = all(
        item["parity"]["mismatch_count"] == 0
        for item in result["archives"].values()
    )
    result["exact_parity_pass"] = exact_pass
    if exact_pass:
        _public_roll_demands.cache_clear()
        _ordered_roll_sequences.cache_clear()
        references["v2"]._public_roll_demands.cache_clear()
        references["v2"]._ordered_roll_sequences.cache_clear()
        _replay(loaded["v2"], references["v2"], check=False)  # Warm once.
        _, old_times, new_times = _replay(loaded["v2"], references["v2"], check=False)
        if len(old_times) != len(new_times):
            raise ValueError("timed replay eligibility diverged")
        v2_p95 = _p95(old_times)
        v3_p95 = _p95(new_times)
        result["speed_preflight"] = {
            "eligible_count": len(new_times),
            "frozen_v2_incremental_p95_ms": v2_p95,
            "v3_incremental_p95_ms": v3_p95,
            "p95_reduction_ms": v2_p95 - v3_p95,
            "v3_incremental_median_ms": median(new_times),
            "stage_profile": _stage_profile(loaded["v2"]),
            "engineering_stop": v3_p95 > 27.0,
        }
        result["new_train_capture_permitted"] = v3_p95 <= 27.0
    else:
        result["new_train_capture_permitted"] = False
    output = args.output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print(json.dumps({
        "output": str(output),
        "exact_parity_pass": exact_pass,
        "new_train_capture_permitted": result["new_train_capture_permitted"],
        "speed_preflight": result.get("speed_preflight", {}),
    }, sort_keys=True))
    return 0 if exact_pass else 2


if __name__ == "__main__":
    raise SystemExit(main())
