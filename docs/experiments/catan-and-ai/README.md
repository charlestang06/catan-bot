# Catan & AI benchmark coverage

The [catalog snapshot](catalog.json) records 106 projects from the live
[Catan & AI GitHub overview](https://catan-and-ai.org/github-1/) on December 6,
2026. A project can contain several policies or provide an engine, environment
or benchmark. The catalog tracks project coverage while the game manifests
identify individual policies. The [public Git HEAD audit](source-heads.json)
resolved 102 of 105 GitHub sources. Canopy documents a 1v1 ruleset, which
requires a 1v1 evaluator and V12 policy configuration for a direct matchup.
The [Papers index snapshot](papers.json) contains 54 entries. Those entries
still need a policy-level audit.
[Canopy source and rules](https://github.com/cullback/canopy) ·
[Catan & AI papers](https://catan-and-ai.org/papers-1/)

The first adapter runs upstream Catanatron Simple, Random and Weighted Random
with the referee's legal menu and a per-seat random stream. It has no access to
other players' hands or the dice stream. The adapter declines domestic offers
because these upstream policies only select from the ordinary menu.
Search policies that inspect or copy game state need a separate integration.

## Local smoke

The production research runner resolved all eight games on board 986120601.
Both the heuristic reference and V9 won all four focal assignments.
The field used one copy of each Catanatron policy and tests game completion
and seat rotation on a single board. [Smoke results](catanatron-smoke-results.json)

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m colonist_rl.v9_research \
  --manifest docs/experiments/catan-and-ai/catanatron-smoke.json \
  --output runs/catan-and-ai-catanatron-smoke-production --cache runs/research-cache --workers 2
```

## Compact256 development

The V12 experiment's native Compact256 control is the focal V12 policy in
this development run. V11 Posterior Counters is the paired reference. The
development manifest uses a separate board and the Compact256 runner's
clockwise counteroffer rules. This mixed field gives an integration check
against three policy implementations. Individual strength estimates require
separate panels.

In the [mixed-field results](compact256-catanatron-development-results.json),
both policies won 4/4 with zero unresolved assignments and zero paired gains
or reversals. Compact256's per-game focal decision p95 ranged from 194 to
572 ms, versus 15 to 21 ms for V11. The Compact256 workers recorded zero
fallbacks, losses, rebuilds and resyncs. There was one independent board,
so this run cannot estimate uncertainty across boards.

The Compact256-capable research checkout is
`runs/v11-compact-policy-20261204` (HEAD
`9f7eb39f8e37b9a88d85d524814f9221583d5519` with local changes). Copy its current `src/` and
`pyproject.toml` to a separate runtime directory, apply
[the two runner changes](compact256-runtime.patch) there with `git apply`,
copy `src/colonist_rl/adapters/catanatron_players.py` from this repository
into that runtime, and link its `runs/` to the original checkout's `runs/`
for the pinned native assets. The result manifest fingerprints the full
runtime. The original research checkout is preserved.

```sh
base="$PWD/runs/v11-compact-policy-20261204"
runtime="$PWD/runs/catan-and-ai-compact256-runtime"
PYTHONPATH="$runtime/src" PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  COLONIST_COMPACT256_PACKAGE="$base/runs/compact-original-m3" \
  COLONIST_COMPACT256_OSP_BRIDGE="$base/runs/qualification/publisher-original-c78a3b3/upstream/Bridges/catanatron" \
  "$base/.venv/bin/python" -m colonist_rl.v9_research \
  --manifest docs/experiments/catan-and-ai/compact256-catanatron-development.json \
  --output runs/catan-and-ai-compact256-development --cache runs/research-cache --workers 2
```

## Individual Catanatron development fields

Each field uses three copies of one opponent, board 986120603, and all four
focal chairs for both V11 and Compact256. The mixed field uses board
986120602. All four-chair blocks use paired chance seeds and a 4,000-step
cap. The same board across the individual fields controls for layout
differences. These are one-board development screens.

| Opponent field | V12 wins | V11 wins | Unresolved games | V12 per-game focal decision p95 |
|---|---:|---:|---:|---:|
| Catanatron Simple ×3 | 4/4 | 4/4 | 0 | 142–306 ms |
| Catanatron Random ×3 | 4/4 | 4/4 | 0 | 317–518 ms |
| Catanatron Weighted Random ×3 | 4/4 | 4/4 | 0 | 203–289 ms |

Each field had zero paired win gains and reversals. Compact256 used one
fallback in the Simple field. In the other 11 Compact256 games it used zero
fallbacks. No worker was lost, rebuilt or resynced. The timing was collected
on this Mac while other research jobs were running. Each field has one
independent board, so across-board uncertainty is unavailable.
[Individual results and worker receipts](compact256-individual-results.json)

Replay any of the three `compact256-vs-catanatron-*.json` manifests with the
Compact256 runtime above and a separate output directory. The runner shares
the results cache across fields and records each block's provenance.

## Strength comparison

An opponent must provide a pinned policy and any weights needed for inference.
Record its supported board, player count, market behavior, decision budget and
information access. Before collecting confirmation games, verify the adapter
on development boards and freeze a separate board panel, the seat schedule,
game caps and success criteria. Log legal-action failures and unresolved games
alongside wins and decision latency. For paired inference, resample complete
boards so games on the same layout remain grouped.

The individual screens keep V11 as a shared control. A leaderboard also needs
the strongest compatible challengers seated against one another on the same
boards and under the same information and budget conditions. The one-board
screens leave the state-of-the-art question open.

The existing [Compact256 qualification](../v12-compact256/README.md) has a
stronger field on eight independent boards against the published FP32
Lanzenbrecher. The native control won 7/32 and the batch-trading variant won
8/32. That study used its registered mixed-worker bridge. Its evidence
remains tied to that market and opponent revision. The current shared
counteroffer runner rejects the older Lanzenbrecher adapter when Compact256
is seated, so a new comparison requires support for both worker types in
the same table.

## TSVRN9 v89w development

The [v89w field](compact256-vs-v89w.json) seats three replicas of the published
TSVRN9 v89w policy at revision `d8f15330c14ecf7e63a310407adc2b6e7b18c265`
against V12 and V11, with all four focal chairs on board 986120604.
The production counteroffer referee hosts the field. The upstream adapter
proposes, accepts or declines, and chooses a trading partner. Its interface
does not generate counteroffers. [TSVRN9 adapter and setup](../../../integrations/v89w/README.md)

Apply the [v89w runtime patch](compact256-v89w-runtime.patch) after the
Catanatron runtime patch. Copy `src/colonist_rl/adapters/v89w.py` to the
runtime's adapters directory. Set `COLONIST_V89W_HOME` to the built upstream
checkout, and run the shared command above with the v89w manifest and
`--output runs/catan-and-ai-compact256-v89w`. The runner binds the
v89w model, executable, and search settings to the cached games.

Use the [panel readout](read_panel.py) to verify saved results before
publishing. It checks the frozen assignment coverage, source and cache
digests, then recomputes paired outcomes from the per-seat game records.
The 95% paired interval resamples whole boards and is omitted for a
single-board screen or unresolved pairs.

```sh
.venv/bin/python docs/experiments/catan-and-ai/read_panel.py \
  runs/catan-and-ai-compact256-v89w --cache runs/research-cache
```

V12 won 2/4 and V11 won 4/4. All eight games resolved. V12 lost two
paired wins and gained none, a −50 percentage-point difference on this
board. V12 recorded zero worker fallbacks, losses, rebuilds, and resyncs.
Per-game focal decision p95 was 136–196 ms for V12 and 6–12 ms for V11.
The one-board screen leaves uncertainty across boards unmeasured.
[Verified v89w results](compact256-v89w-results.json)

## Promising four-player candidates

The current slate prioritizes published four-player policies with runnable
checkpoints and an existing or tractable bridge into the local referee.
The Catanatron menu players above remain calibration controls.

| Candidate | Pin | Local evidence |
|---|---|---|
| TSVRN9 v89w | `d8f15330c14ecf7e63a310407adc2b6e7b18c265` | Development field complete, with V12 at 2/4 and V11 at 4/4 |
| catanrl-v2 4p greedy | `openhex-4p-v2.4`, PPO epoch 3650 | Strict local self-play completed, V12 1/4 and V11 2/4 in the completed development field |
| Lanzenbrecher FP32 | Publisher revision `c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c`, 64 visits | Existing eight-board Compact256 qualification with a pinned mixed-worker bridge |

The catanrl-v2 release declines domestic offers. Its upstream bridge can
rebuild from the current seat snapshot when the referee's atomic discards
are absent from the native action log. The worker runs with strict action
validation. [catanrl-v2 integration](../../../integrations/catanrl_v2/README.md)

The [v89w confirmation manifest](compact256-vs-v89w-confirmation.json)
freezes eight fresh layouts, all four focal seats per layout, and the
same V11 and V12 policies and opponent pin as development. All 64 games
must resolve before interpreting the paired effect. A 95% whole-board
bootstrap interval entirely above or below zero supports a directional
difference between V11 and V12 in this field. Report worker failures,
fallbacks, and per-game decision latency with the wins. This comparison
uses three v89w opponents in both arms.

Against catanrl-v2 on development board 986120606, V12 won 1/4 and V11
won 2/4. All eight games resolved. V12 gained one paired win and lost
two. Compact256 recorded zero worker fallbacks, losses, rebuilds, or
resyncs. Per-game focal decision p95 ranged from 113–170 ms for V12
and 5–9 ms for V11. [Verified development results](compact256-catanrl-v2-results.json)

The [catanrl-v2 confirmation manifest](compact256-vs-catanrl-v2-confirmation.json)
uses eight additional layouts, disjoint from development and the v89w
confirmation panel. It applies the same paired outcome criterion and keeps
all four focal assignments on each layout for both arms.

## Common-table confirmation

V12, V11, TSVRN9 v89w and catanrl-v2 each occupy one seat in every
game. The [six lineup manifests](mixed/) freeze all clockwise opponent
orders. Each order has two fresh boards and rotates through all four
focal seats, for 48 games total and two instances of every labeled
seat permutation. Board seeds 986120630–986120641 are distinct from the
development and homogeneous confirmation boards.

Score the winner in referee seat coordinates. Report each policy's wins
and the paired win-rate gaps between policies in the same games, along
with incomplete games and runtime failures. Resample complete four-game
boards within each opponent order. Use two-sided Bonferroni-adjusted
intervals over all six win-rate gaps. Declare a sole leader only when all
48 games resolve and the leader's interval against each other policy
excludes zero in the leader's favor. The result describes this four-policy
field under the pinned rules and decision budgets.

Apply [the single-arm runtime patch](mixed-runtime.patch) after the
catanrl-v2 runtime patch. Set both upstream worker environments and run
the production research CLI once per manifest with distinct output
directories and the shared cache.

To reconstruct the current confirmation runtime from the original local
Compact256 research checkout, use [the runtime preparation script](prepare_runtime.sh).
It copies the research sources into a fresh directory, applies the adapter
patches, and links the existing native assets. Run it with `mixed` as the
third argument for the common table.

```sh
docs/experiments/catan-and-ai/prepare_runtime.sh \
  runs/v11-compact-policy-20261204 runs/catan-and-ai-repro-runtime mixed
```

The reconstructed source digest matched the frozen common-table manifest.
The original Compact256 checkout and installed assets are required.
