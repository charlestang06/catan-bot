# Public BUY Continuation Preservation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve an original legal BUY when its known post-cost hand can still reach the point build that an optional purchase comparator would choose instead.

**Architecture:** Add one off-by-default flag to `PublicOptionPurchasePolicy`. A small helper enumerates at most two public maritime trades from the already computed post-BUY projection and checks an actual projected build with the existing transition validator. The manifest runner records and constructs this flag only for the option arm. Existing scores and unsupported-context behavior stay fixed.

**Tech Stack:** Python 3.13/3.14 compatible code, pinned Catanatron 3.3.0 engine, pytest and Ruff.

**Spec:** [public-buy-continuation-protocol-2026-11-06.md](../../public-buy-continuation-protocol-2026-11-06.md)

## Global constraints

- Preserve original legal root Action identity and return the original parent `TurnPlan` when guarding.
- Do not read a hidden card draw, future RNG, opponent private state or EVAL outcomes.
- Stop a capped incomplete search by preserving BUY; never treat a partial negative as proof.
- Do not change the old option score, credit, pass reserve or default flag.
- Keep the frozen smoke and development seeds from the spec, with no overlapping heavy run.

---

### Task 1: Route proof and policy guard

**Files:**
- Create: `tests/fixtures/public_buy_two_trade_city_before.json` (copy exact saved public envelope)
- Modify: `tests/test_public_option_purchase.py`
- Modify: `src/colonist_rl/public_option_purchase.py`

**Interfaces:**
- Consumes: `Observation`, `ProjectedTurn`, `_Geometry`, `_Work`, `_candidates`, `_transition`, `PlannedStep` from the existing public planner.
- Produces: `PublicOptionPurchasePolicy(parent, enabled=True, preserve_buy_build=False)` and a bounded private route check returning found/not-found/incomplete.

- [ ] Copy the exact archived fixture and assert its SHA-256. Add a test that old option chooses trade→CITY15 but `preserve_buy_build=True` returns the exact parent BUY object and reports a two-trade route to CITY15. Add a negative trade→build case whose post-BUY hand cannot reach that target, a PASS case without a route, and a node-cap case that preserves BUY. Assert default-disabled and explicit false decisions remain identical.
- [ ] Run the new tests and confirm failure from the absent flag/helper, not fixture or import errors.
- [ ] Implement the smallest deterministic route enumerator: check direct build, then legal one-trade states, then legal two-trade states using existing port/bank/shape transition checks. Charge work before each attempted transition and return incomplete on cap. Call it only when the old option is about to override BUY.
- [ ] Run the new tests; fix only failing behavior. Run the full existing option test file and Ruff on touched files.
- [ ] Review that the returned action is the original menu object, future routes remain intentions, and no mutable Observation state is changed.

### Task 2: Manifest flag and construction

**Files:**
- Modify: `tests/test_experiment_cli.py`
- Modify: `src/colonist_rl/experiment_cli.py`

**Interfaces:**
- Consumes: `preserve_buy_build` keyword from Task 1.
- Produces: validated option-arm `preserve_buy_build: bool` and a policy factory passing that exact flag.

- [ ] Add tests that only `public_option_purchase` accepts a boolean `preserve_buy_build`, default false is recorded, true constructs a guarded wrapper, and other arms or non-boolean values fail preflight.
- [ ] Run the new tests and confirm expected failure.
- [ ] Implement the small schema/factory change without changing other arm factories.
- [ ] Run affected CLI tests, option tests, Ruff and diff check.

### Task 3: Frozen paired screen and decision

**Files:**
- Create: `docs/public-buy-continuation-results-2026-11-06.md`
- Create under ignored `runs/swarm-2026-11-04/agent-research/public-buy-continuation-001/`: source-bound smoke/screen manifests, run outputs, analyzer readouts and archive hash manifest.

**Interfaces:**
- Consumes: the manifest runner, `experiment_analysis --followthrough`, Task 1 and Task 2.
- Produces: reproducible matched results and a clear retain/retire/inconclusive decision under the frozen spec.

- [ ] Freeze exact smoke and screen manifests with source/versions hashes; run one smoke board and check root legality, complete outcomes and interventions.
- [ ] Tell Root immediately before the eight-board multi-arm screen. Run the predeclared panel only when no other heavy fit/game screen overlaps.
- [ ] Analyze all matched boards with the hash-verifying analyzer and own-turn follow-through; inspect every guarded changed turn and adverse case.
- [ ] Write the result with exact counts, whole-board uncertainty, latency scope, source/runtime identities, and the frozen decision rule. Preserve raw artifacts and SHA-256 copies.
- [ ] Run final affected tests, Ruff, `git diff --check`, source/run hash validation; commit and send Root the worktree path, commit and evidence.
