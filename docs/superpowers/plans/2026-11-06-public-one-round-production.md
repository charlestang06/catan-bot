# Public One-Round Production Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Test whether a public one-round point-affordability option improves the complete game's bank-trade versus END decision.
**Architecture:** A pure dice dynamic program consumes only an immutable public Observation and a planner-projected legal root. An opt-in policy wrapper delegates to the raw planner first and considers current legal END/bank roots only after an eligible END fallback. A small TRAIN capture script saves full public before views; the existing paired runner handles fresh gameplay.
**Tech Stack:** Python 3.13, pinned local virtualenv, pytest, Ruff, JSONL, existing Catanatron-backed evaluator.
**Spec:** docs/public-one-round-production-protocol-2026-11-06.md

## Global constraints

- Base commit 7d11170, isolated worktree only; raw planner source unchanged.
- Forecast credit 50,000,000 score units; END margin 10,000,000; four exact 2d6 rolls.
- Standard four-player public information only; no hidden future RNG or hidden opponent resources.
- TRAIN 138340000..007; smoke 138349999; development 138350000..007.
- Do not run smoke/development unless all pre-game gates pass.
- No EVAL labels; no source changes after the source hash is frozen for any game screen.

---

### Task 1: Pure public probability

**Files:** Create src/colonist_rl/public_round_forecast.py; create tests/test_public_round_forecast.py.

**Interfaces:** point_probability(view: Observation, projected: ProjectedTurn, bank_endpoint: ResourceVector, shape: _Shape) -> int returns favorable integer dice mass out of 36^4. Public bounds helper intersects _initial_projection bank bounds with view.beliefs.

- [ ] Write tests for a 7 yielding no production, exact 6 token four-roll probability, correlated two-resource production from one roll, city and connected-settlement recipes, bank-shortage behavior, and hand cap.
- [ ] Run the focused tests and verify they fail on absent functions.
- [ ] Implement public production vectors by dice number from board tiles, robber and visible buildings; use integer dynamic programming over capped hand and bank.
- [ ] Run focused tests and Ruff; commit the pure evaluator.

### Task 2: Static and forecast wrappers

**Files:** Extend src/colonist_rl/public_round_forecast.py; extend tests/test_public_round_forecast.py.

**Interfaces:** PublicRoundOptionPolicy(parent: PublicTurnPlannerPolicy, mode: Literal["static","forecast"], enabled=True).plan(view) -> TurnPlan; .last_diagnostics -> JSON-ready dict.

- [ ] Write failing tests showing that both modes call one raw parent, use the identical original END/bank roots, preserve parent search diagnostics, return original action identity, abstain on endpoint disagreement, and refuse a second anticipatory trade in one own turn.
- [ ] Run focused tests to see expected failures.
- [ ] Implement the minimal selection and diagnostics with fixed score/margin; delegate unsupported, direct-build and capped cases.
- [ ] Run focused tests and Ruff; commit wrapper.

### Task 3: Experiment arm and TRAIN capture

**Files:** Modify src/colonist_rl/experiment_cli.py and src/colonist_rl/paired_gameplay.py; create src/colonist_rl/public_round_probe.py and scripts/public_round_train_probe.py; extend tests/test_experiment_cli.py and tests/test_paired_gameplay.py; create tests/test_public_round_probe.py.

**Interfaces:** arm kinds public_round_static and public_round_forecast; collector writes complete observation_to_dict public before views and manifest/source hashes. The existing _PlannedPolicyAdapter records wrapper diagnostics and candidate step after views.

- [ ] Write failing manifest/factory tests and a synthetic collector test using a public before view.
- [ ] Run the focused tests to verify failure.
- [ ] Add only the two opt-in arm kinds, enrich changed-step detail capture, and build the raw TRAIN collector with fixed seeds and result hashes.
- [ ] Run focused tests, full relevant suite and Ruff; commit code. Freeze the resulting source SHA before games.

### Task 4: TRAIN pre-game gate

**Files:** Create experiment artifacts under runs/public-round-forecast-2026-11-06 in the isolated worktree; create docs/public-one-round-production-results-2026-11-06.md.

- [ ] Notify root before 32-game TRAIN capture. Run raw-only capture on fixed seeds.
- [ ] Evaluate both wrappers offline on every eligible full public before view, preserving game/turn order. Save selection/score/probability/timing records and hashes.
- [ ] Check at least eight forecast-versus-static changes on at least four boards, action identity, one override per turn, incremental p95 at most 25 ms, and first-12 outcome-blind conceptual review.
- [ ] If any gate fails, document exact counts and stop. Do not run smoke or fresh screen.

### Task 5: Conditional fresh screen

**Files:** Same artifacts/results document; two frozen manifests.

- [ ] Only after Task 4 passes, notify root and learning coordinator before each multi-board run.
- [ ] Run one excluded smoke board with raw/static/forecast and verify complete resolved action identity/no loop/no missed win.
- [ ] Run eight fresh matched development boards and follow-through analysis. Compare wins, VP, all-game resolution, changed-case behavior and bounded latency with frozen advancement rule.
- [ ] Commit exact manifests, results, source/artifact hashes and verdict; report to root. No retuning on these boards.

## Self-review

The plan covers the fixed public proxy, exact original-root action, opt-in controls, disjoint roles, pre-game gate, conditional screen, and evidence retention. The only heavier work is conditional on the cheap gate; no result can be called strength without fresh complete games and independent confirmation.
