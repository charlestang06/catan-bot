# Public One-Round Resource-wise Throughput v3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Reuse exact per-resource bank trajectories across END/bank endpoint scenarios to meet the fixed 25 ms incremental p95 gate.
**Architecture:** Preserve v1 scalar and v2 batch functions as exact references. A new resource-wise function computes one four-roll payout trajectory for each unique public (resource, initial bank stock) pair, then assembles all scenario hands at aligned sequence indices. Only the forecast wrapper's mass call changes; raw/static policy behavior stays frozen.
**Tech Stack:** Python 3.13, NumPy 2.5.4 pinned runtime, pytest, Ruff, existing public probe and paired runner.
**Spec:** docs/public-one-round-resourcewise-v3-protocol-2026-11-06.md

## Global constraints

- Separate branch from immutable v2 0ffafda; preserve v1/v2 failed records.
- Exact same public proxy, 50,000,000 credit, 10,000,000 margin, original legal roots, endpoint abstention and one-trade guard.
- New TRAIN 138380000..007; excluded smoke 138389999; development 138390000..007.
- Commit code/source SHA before v3 TRAIN; no outcomes or review artifacts in parity; no screen after a failed pre-game gate.

---

### Task 1: Resource-wise exact mass

**Files:** Modify src/colonist_rl/public_round_forecast.py; extend tests/test_public_round_forecast.py.

**Interface:** resourcewise_point_affordability_masses(view, scenarios) returns one exact integer weighted mass per ordered projected-state/shape/bank-endpoint scenario, with no more than 42 standard scenarios.

- [ ] Write failing fixed synthetic tests against both existing scalar and batch calculators for correlated/shortage/robber/city/settlement/no-goal/ready and many-scenario cases.
- [ ] Run the tests and verify failures.
- [ ] Implement per-resource unique-bank trajectory reuse and same-index hand assembly; enforce a bounded scenario guard.
- [ ] Run focused tests and Ruff; commit.

### Task 2: Wrapper integration and parity

**Files:** Modify src/colonist_rl/public_round_forecast.py; extend tests/test_public_round_forecast.py.

- [ ] Write failing wrapper tests counting one resource-wise mass call and comparing original root, score, diagnostics, parent call count and turn guard with an injected v2 batch reference.
- [ ] Change only forecast mass call, run focused and relevant existing suites and Ruff; commit.
- [ ] Replay archived v1 and v2 public before views read-only against their frozen source references; compare exact root/action/score/diagnostic/search work with no outcomes or judge packet.
- [ ] Warm once and then time the archived v2 public-view replay; stop before new TRAIN if v3 incremental p95 exceeds the frozen engineering threshold of 27.0 ms. Record two-view stage timings without outcomes.

### Task 3: Frozen v3 raw TRAIN probe

**Files:** Modify src/colonist_rl/public_round_probe.py for v3 seeds and protocol identity; extend tests/test_public_round_probe.py.

- [ ] Write a failing fixed-seed/manifest identity test.
- [ ] Update only probe constants/metadata, run relevant suite and lint, commit and record source SHA.
- [ ] Notify root and learning coordinator before the 32-game raw TRAIN capture, then run fixed new seeds and offline comparison.
- [ ] Check all pre-game gates and seal a separate choice-blind public first-12 packet/review before joining actions. Stop before smoke on any failure.

### Task 4: Conditional game screen and report

**Files:** Create docs/public-one-round-resourcewise-v3-results-2026-11-06.md; save exact manifests and a compressed evidence archive under runs/public-round-resourcewise-v3-2026-11-06.

- [ ] Only if all pre-game gates pass, coordinate then run excluded smoke and eight-board fresh development panel with follow-through.
- [ ] Apply fixed advancement rule, preserve adverse cases, source/result hashes and unused seeds.
- [ ] Commit report and artifacts and send root the verdict. Do not retune on failed data.

## Self-review

The plan isolates one throughput mechanism and retains exact decision semantics, archived parity, prospective disjoint TRAIN gating, conditional games and durable results.
