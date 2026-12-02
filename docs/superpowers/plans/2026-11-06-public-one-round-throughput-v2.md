# Public One-Round Throughput v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Shorten exact public four-roll endpoint scoring enough to pass the existing 25 ms incremental feedback-loop gate.
**Architecture:** Keep the v1 scalar calculator as the reference. Batch all endpoint scenarios for original legal END/bank roots over a cached exact 11^4 dice-total table with NumPy integer arrays, in chunks of 16; only the forecast wrapper's mass calculation changes. Reuse the raw full-public TRAIN collector with new frozen seeds.
**Tech Stack:** Python 3.13, NumPy in the pinned virtualenv, pytest, Ruff, existing paired experiment runner.
**Spec:** docs/public-one-round-throughput-v2-protocol-2026-11-06.md

## Global constraints

- V1 branch and artifacts stay unchanged; v2 source is committed before new game collection.
- Exact same four-roll public proxy, score credit 50,000,000, trade margin 10,000,000, original legal roots and one-trade guard.
- V2 TRAIN 138360000..007; smoke 138369999; fresh development 138370000..007. No v1 TRAIN outcome or judge packet tuning.
- All gates in the spec are mandatory; no smoke/development if any pre-game gate fails.

---

### Task 1: Exact batch mass

**Files:** Modify src/colonist_rl/public_round_forecast.py; extend tests/test_public_round_forecast.py.

**Interface:** batch_point_affordability_masses(view, scenarios) returns one integer favorable dice mass per ordered (projected state, shape, bank endpoint) scenario; all entries share the fixed public buildings/robber and use at most 16 scenarios per vectorized batch.

- [ ] Write failing equivalence tests against unchanged scalar point_affordability_mass for fixed synthetic correlated production, robber, shortage, city/settlement, no-goal, already-affordable and endpoint cases.
- [ ] Run focused tests and verify failures.
- [ ] Add cached 11^4 ordered total/weight table and integer batch simulation with exact shortage/cap semantics.
- [ ] Run focused tests and Ruff; commit.

### Task 2: Wrapper batch integration

**Files:** Modify src/colonist_rl/public_round_forecast.py; extend tests/test_public_round_forecast.py.

**Interface:** PublicRoundOptionPolicy.plan uses one batch call for all forecast endpoint scenarios, fills the same per-root diagnostics and score fields, and returns the identical original Action object selected by v1 scalar reference.

- [ ] Write failing synthetic scalar-vs-batch wrapper tests for root, score, diagnostics, one parent call and turn guard.
- [ ] Run failing tests, then replace only per-root scalar mass calls with one batched call after root projections.
- [ ] Run focused plus relevant existing tests and Ruff; commit.

### Task 3: Frozen v2 probe

**Files:** Modify src/colonist_rl/public_round_probe.py only for v2 fixed seed/protocol identity and a true separate choice-blind packet workflow; extend tests/test_public_round_probe.py.

- [ ] Write a failing test for the v2 fixed seed declaration and clean public packet extraction.
- [ ] Implement fixed v2 probe constants and source/version metadata without changing scoring or gameplay.
- [ ] Run relevant suite and lint, commit code, record source-tree SHA-256.
- [ ] Coordinate CPU timing with root/learning; run the eight-board/32-game raw TRAIN capture and offline comparisons only.
- [ ] Check every pre-game gate, record hashes and public blind review; stop before smoke if any gate fails.

### Task 4: Conditional fresh screen and report

**Files:** Create docs/public-one-round-throughput-v2-results-2026-11-06.md and tracked compressed evidence archive; conditional smoke/development manifests under runs/public-round-throughput-v2-2026-11-06.

- [ ] Only if Task 3 passes, notify root/learning before smoke and development, run the frozen manifests, then follow-through analysis.
- [ ] Compare the exact advancement gates, preserve all adverse cases, and commit source/result hashes.
- [ ] Report verdict and unused seeds to root. Do not retune on these boards.

## Self-review

The plan isolates the calculation optimization, exact scalar equivalence, source freeze, disjoint TRAIN gate and conditional screen. Result recording happens even when the pre-game gate fails.
