# Fast paired experiment loop

For current V9 research, use the
[V9 research runner](v9-research.md). It uses the production multi-offer market,
resumes four-seat board blocks, and reuses compatible baseline blocks across
challengers. The older runners below retain their original policy and game rules.

Use one JSON manifest to compare public policies on the same board seeds and
four focal seats. The [paired CLI](../src/colonist_rl/experiment_cli.py) calls
the existing evaluator; the [analysis command](../src/colonist_rl/experiment_analysis.py)
reads saved artifacts without replaying games. The
[first search-budget screen](search-budget-results-2026-11-06.md) is a complete
worked example. The [purchase-option](public-option-purchase-results-2026-11-06.md)
and [future-pruning](public-future-pruning-results-2026-11-06.md) screens show
changed-decision and timing readouts.

For a proposed trade or build sequence, use the
[public route fact replay](public-fact-replay.md) on a SHA-bound observation
before running this paired game panel. It verifies that the exact current root
and named immediate continuations are feasible under a public-consistent
engine witness; strategic ranking still needs separate evidence.

## Quick screen for guarded planner variants

Use the [resumable matched runner](../tools/fast_paired_study.py) for the
guarded raw, Knight/city, recipe, victim, destination-road, and road-defense
policies. It keeps the four seats and a common chance stream. When arms
have the same opening rule, it runs one simulator until their exact legal
moves differ. Then it copies the simulator and opponent state for each
continuation. Each resolved board/seat is written immediately. The first
arm is the reference.

Run a small smoke and review the changed public roots before opening the
eight-board mixed-opponent screen. The examples use the board seeds from
the throughput study. Use fresh, disjoint seeds for a new hypothesis and
reserve fresh boards for confirmation.

```sh
PYTHONPATH=src python -m tools.fast_paired_study \
  --role smoke --board-start 169208099 --out runs/fast-experiments/smoke \
  --workers 2 --arms raw both

PYTHONPATH=src python -m tools.fast_paired_study \
  --role screen --board-start 169208000 --out runs/fast-experiments/screen \
  --workers 6 --arms raw both --control-cache runs/fast-experiments/controls
```

Rerun the same command to resume. Worker count can change between attempts.
Each `cases/<board>-<seat>.json` contains the exact public observation and
legal choices at the saved action splits in `payload.first_splits`.
`summary.json` reports changed traces, paired wins, whole-board intervals
on complete panels of eight or more boards, and actual post-setup engine
work. The optional control cache reuses terminal results only when the
source, engine, policy, board, seat, opponent table and chance domain
match. Omit it when you need exact candidate-vs-control action splits.

For independent machines with compatible runtimes, start the same panel
in a separate directory on each with `--shard 0/2` and `--shard 1/2`.
Combine the sealed case files under one matching run directory and rerun
with the default shard to aggregate. Partial shards report completed
assignments without a win comparison.

### Observation reuse

Public simulator evaluation and the matched study driver reuse immutable
observations for each viewing seat until the next action, offer, or reset.
Keep the cache disabled when directly editing the underlying engine state.
A local 12-game comparison on boards 413–415 took 30.90 seconds without
reuse and 18.85 seconds with reuse. All recorded focal public transitions,
game resolutions, and win totals matched. This timing is from one run.

On 115 saved post-roll menus from board 413, the faster deterministic
seed encoder gave identical turn plans. In one alternating-order replay,
median planning latency went from 5.69 to 5.12 ms and p95 went from 28.58
to 28.09 ms. These timings exclude observation capture.

### Local worker sweep

The December 2 benchmark timed four policies on the same four boards,
using every focal seat and the mixed opponent table. Every arm outcome,
action trace, roll sequence, and intervention log matched the independent runs.
The archived timing and outcome rows are bound to source commit `3292d042`.

| Execution | Workers | Wall seconds | Post-setup engine steps |
| --- | ---: | ---: | ---: |
| Independent | 4 | 39.59 | 18,846 |
| Shared | 3 | 24.65 | 7,979 |
| Shared | 4 | 24.33 | 7,979 |
| Shared | 6 | 16.72 | 7,979 |
| Shared | 8 | 26.89 | 7,979 |

Six workers led this single sweep on the eight-core Mac. Start with four
when other experiments share the machine. To repeat the comparison, use
`--role benchmark --board-start 169209100 --arms raw victim roads both`
with a separate output directory for each worker count. Use `--independent`
for a reference run at four workers. Wall time includes worker startup,
simulation, and publication of case files. The one-board smoke completed
in 7.75 seconds. The fresh 64-game screen completed in 29.37 seconds and
saved 22 exact public disagreements for review.

For learned scorers that share the same root menu, collect a common set
of [matched action effects](../tools/race_action_effects_study.py) once
and use the same archived labels for each scorer. A planner-vs-planner
win includes downstream differences between their policies. An action
label requires a matched continuation after the forced root.

## 1. Freeze one question

Start from the archived [budget manifest](../runs/swarm-2026-11-04/agent-research/search-budget-001/screen-manifest.json)
and give the new study **new, disjoint board seeds**. Set `role` to `smoke`,
`development`, `validation`, or `final_test`; this declaration does not check
other archives for reused seeds. Require at least two arms and name the control
with `reference_arm`. A public planner arm records every `TurnPlannerConfig`
field and `gain_margin_micro`. The `city_before_purchase` and
`public_option_purchase` arms are opt-in. The public planner prunes impossible future
actions. To benchmark the older search that charged invalid candidates against
the search budget, set `config.prune_invalid_future` to `false` in the study
manifest. A `graph_checkpoint` arm requires an exact checkpoint SHA-256. The
same evaluator supports three named random, heuristic, greedy-no-trade, or pinned native
opponents in the lineup. This CLI currently requires `no_offers: true` and has
no historical-policy pool.

The control can itself be a `graph_checkpoint`: matched parent and trained
checkpoints can run as a neural-only panel. The declared `reference_arm` runs
first, and every checkpoint keeps its own exact SHA-256 binding. A
[one-board engine smoke](graph-only-paired-smoke-2026-11-06.md) verified this
path with two identical parent checkpoint arms and matching public traces.

Keep the hypothesis, changed configuration field, control, and stop rule in a
small protocol before running. Begin with one excluded smoke board, then a
modest fresh development panel. Reserve independent validation and final
boards for a frozen promising candidate. Changed actions, early/mid
predictions, and teacher agreement are diagnostics, not playing-strength wins.

## 2. Run and inspect

From the repository root in an environment with the pinned dependencies:

```sh
PYTHONPATH=src python -m colonist_rl.experiment_cli \
  --manifest /absolute/path/to/new-manifest.json \
  --output-root /absolute/path/to/experiment-runs

PYTHONPATH=src python -m colonist_rl.experiment_analysis \
  --run-dir /absolute/path/to/experiment-runs/paired-... \
  > /absolute/path/to/analysis.json

# Add first-divergence turn paths when candidate steps were captured.
PYTHONPATH=src python -m colonist_rl.experiment_analysis \
  --run-dir /absolute/path/to/experiment-runs/paired-... \
  --followthrough --detail-limit 32 \
  > /absolute/path/to/followthrough-analysis.json
```

The CLI prints the new run directory. It writes `manifest.json`, an append-only
`games.jsonl`, and `summary.json`. Set `capture_candidate_steps: true` when
first action divergences and public after-action confirmation matter; then it
also writes `candidate_steps.jsonl`. Each completed game row is synced after
its captured steps. The `wall_seconds` deadline starts after preflight, is
checked between evaluator decisions, and is a soft gameplay limit. An
incomplete or invalid panel returns nonzero but preserves finished journals.

The run records the input and expanded manifest, project source-tree SHA,
pinned engine installation identity, optional checkpoint hashes, and checks
source/manifest/checkpoint identity again after play. The analyzer verifies
saved artifact digests and the declared reference. It compares only complete
boards shared by an arm and its control. A win-rate difference is present only
if every game in those matched boards resolved; search-work totals remain
descriptive over attempted selections. Trace differences identify where play
first diverged, not which choice was optimal. The `search_work` section keeps
searched-decision latency and reason counts separate from latency over all
policy selections. A lower attempted-node count alone is not a runtime gain;
compare timing and coverage on the same boards.

The optional `--followthrough` report uses the same verified saved artifacts.
For each matched seat whose **first** divergence is a different action in the
same captured state on the focal player's own turn, it records both action
sequences through that turn, their first city or settlement, whether the next
action is a point build, and their known victory points at a recorded turn end.
The aggregate covers every eligible pair even when `--detail-limit` omits case
details; it reports the eligible, omitted, complete and incomplete counts.
Known turn-end points are `null` if capture ends without an `END_TURN`, a
recorded later turn, or termination. Setup and opponent-turn divergences are
unassessed. Final saved wins appear beside each case only as later outcomes;
neither those wins nor the turn-end point comparison establish which first
action was better. `--followthrough` requires `capture_candidate_steps: true`.

For at least eight matched complete boards, each comparison also reports a
deterministic 20,000-resample percentile interval for paired win-rate and mean
victory-point differences. It resamples whole four-seat boards and omits a win
interval if any matched game is unresolved. With fewer boards it explicitly
reports `insufficient_boards`. These are descriptive uncertainty readouts, not
automatic promotion tests.

## 3. Decide quickly

Read the matched result, intervention frequency, first changed public states,
follow-through, search coverage, latency, truncations, and adverse games.
Retire a mechanism that never changes a decision, fails its mechanical premise,
or has a clear adverse fresh screen. A promising exploratory result earns a
separately frozen confirmation under the [canonical roadmap](agent-research-roadmap.md).
Do not enlarge a weak screen solely to rescue its point estimate.
