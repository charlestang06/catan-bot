"""Time the first eligible act on all 20 positions in the historical card-fork archive.

Run from the repository root:
PYTHONPATH=src:. .venv/bin/python docs/experiments/waiting-cost-pricer/latency/benchmark.py
"""

import argparse
import gzip
import hashlib
import json
import platform
from copy import deepcopy
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter_ns, process_time_ns

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.planner import PlannerPolicy
from colonist_rl.race_action_effects import _key
from tools.fast_paired_study import _configure_worker
from tools.joint_strategy_match import ChanceTape, new_match

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARCHIVE = ROOT / "docs/experiments/v8-expansion-choice/card-forks/boards.jsonl.gz"
PRICER = ROOT / "src/colonist_rl/planner/waiting_cost.py"
POLICY = ROOT / "src/colonist_rl/planner/policy.py"
REPEATS = 6


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkpoint(row, expected, enabled):
    """Recreate both historical planning memory and the original acting menu."""
    board, seat = row["board"], row["seat"]
    driver = new_match(board, seat, "heuristics")
    driver.policies = {i: PlannerPolicy() for i in range(4) if i != seat}
    actor = PlannerPolicy(waiting_cost=enabled)
    tape = ChanceTape(_key(997431, board, seat), driver, reuse_observations=True)
    for _ in range(5000):
        driver.maybe_offer(focal_policy=actor)
        view = driver.view
        if view.context.version >= expected.context.version:
            assert view == expected and actor.waiting_cost_decision is None
            assert actor.destination_plan.target == row["prior_target"]
            return actor, view
        move = actor.act(view) if view.player_id == seat else driver.opponent_action()
        result = tape.step(driver, view, move)
        assert not result.terminated and not result.truncated
    raise RuntimeError("Archived public decision could not be replayed")


def sample(state, site, enabled):
    # A fresh snapshot per call prevents the policy's repeated-observation cache from firing.
    actor, view = deepcopy(state)
    wall_start = perf_counter_ns()
    cpu_start = process_time_ns()
    move = actor.act(view)
    cpu_ms = (process_time_ns() - cpu_start) / 1e6
    wall_ms = (perf_counter_ns() - wall_start) / 1e6
    assert any(a is move for a in view.legal_actions)
    if enabled:
        decision = actor.waiting_cost_decision
        assert decision["stock"]["target"] == decision["price"]["target"] == site
    else:
        assert move.kind == "BUILD_SETTLEMENT" and move.target == site
    return wall_ms, cpu_ms


def describe(values):
    return {
        "median_ms": median(values),
        "p95_ms": quantiles(values, n=100, method="inclusive")[94],
        "max_ms": max(values),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    _configure_worker()
    files = [ARCHIVE, PRICER, POLICY, Path(__file__).resolve()]
    hashes = {str(path.relative_to(ROOT)): digest(path) for path in files}
    with gzip.open(ARCHIVE, "rt") as stream:
        positions = [row for row in map(json.loads, stream) if "observation" in row]
    assert len(positions) == len({row["board"] for row in positions}) == 20
    states = []
    samples = []
    for row in positions:
        view = view_from_dict(row["observation"])
        states.append([checkpoint(row, view, enabled) for enabled in (False, True)])
        samples.append(
            {"board": row["board"], "seat": row["seat"], "target": row["settlement_vertex"]}
        )

    for index, row in enumerate(samples):
        for enabled in (False, True):
            sample(states[index][enabled], row["target"], enabled)

    for repeat in range(REPEATS):
        indices = range(len(samples)) if repeat % 2 == 0 else reversed(range(len(samples)))
        for index in indices:
            row = samples[index]
            for order in (0, 1):
                enabled = bool((repeat + index + order) % 2)
                wall, cpu = sample(states[index][enabled], row["target"], enabled)
                arm = "priced" if enabled else "stock"
                row.setdefault(arm + "_wall_ms", []).append(wall)
                row.setdefault(arm + "_cpu_ms", []).append(cpu)

    summary = {}
    for clock in ("wall_ms", "cpu_ms"):
        stock = [v for row in samples for v in row["stock_" + clock]]
        priced = [v for row in samples for v in row["priced_" + clock]]
        summary[clock] = {
            "stock": describe(stock),
            "priced": describe(priced),
            "paired_extra": describe([p - s for p, s in zip(priced, stock, strict=True)]),
        }
    assert hashes == {str(path.relative_to(ROOT)): digest(path) for path in files}
    result = {
        "hashes": hashes,
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": platform.python_version(),
        "positions": len(samples),
        "paired_repetitions_per_position": REPEATS,
        "warmup_calls_per_arm": len(samples),
        "method": "Replay each actor to the archived public decision. Warm every position and arm. "
        "Time act only on a fresh snapshot each time. Alternate arm order and reverse board order "
        "each repetition. Wall and process CPU times in ms. P95 uses linear interpolation.",
        "summary": summary,
        "samples": samples,
    }
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
