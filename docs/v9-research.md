# V9 research panels

[Find the research entry points](../research/README.md) and [restore historical evidence](../research/archives.md) when a reproduction guide calls for it.

Run current V9 and planner comparisons through the production evaluator and multi-offer
market. This runner supports resumable four-seat board blocks, parallel processes,
and baseline reuse across challengers. It does not use the historical frozen V9
wheel or the neural evaluator's single-offer game rules.

Save a manifest (use fresh boards for your own experiment):

```json
{
  "version": 1,
  "hypothesis": "V9 improves on the previous planner",
  "role": "development",
  "boards": [927640100, 927640101],
  "arms": {
    "champion": "v9",
    "challenger": "planner"
  },
  "reference": "champion",
  "opponent_lineup": ["v9", "v9", "v9"],
  "max_game_steps": 4000
}
```

```sh
PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -m colonist_rl.v9_research \
  --manifest runs/my-study.json --output runs/my-study \
  --cache runs/research-cache --workers 4
```

Repeat the command to resume. Worker count can change. Use a new output directory
when changing the manifest. Keep the cache directory to reuse compatible baseline
blocks across studies; cache keys exclude the other arms, experiment label, and
board panel, but bind the policy, board, opponents, step cap, Python/runtime,
engine identity, and all package Python sources and JSON, PT and NPZ weights. Changing any
package source conservatively invalidates cached baselines too. Policy aliases
are preserved literally; source identity freezes the meaning of `v9` for a run.

Every completed block is atomically published with a digest. An interrupted
four-seat block is rerun; completed blocks survive failures. Concurrent runs may
share the cache. Each output directory has one writer. Keep sources frozen during
execution; workers and the parent check provenance. A source change causes a
failure rather than publishing a successful panel result.

`manifest.json` binds the study and runtime. `results.json` maps each arm/board
to its cache digest and reports paired wins gained/lost and win-rate differences.
Read the corresponding `<cache>/<digest>.json` for full per-game diagnostics,
including trading and decision latency. The CLI also reports cache hits and work
computed on this invocation. Fresh runs schedule matched policies for each board together
and rotate which policy starts first, distributing warm-up and host load across arms. Any unresolved game suppresses that comparison's win
statistics. Results are descriptive, with no automatic promotion or repeated-look
significance test. Roles label intent; they do not enforce disjoint seed splits.

The runner accepts the pinned dynamic V9 (`v9`), classic V9 with direct pricing
(`v9-direct-price` or `v9-dynamic-control`), classic V9 with negotiated pricing
(`v9-negotiated`), all three named discard policies, all four directed V9 presets,
`planner`, `heuristic`, and `greedy_no_trade`. To isolate pricing, use `v9-direct-price` and `v9-negotiated`
as the two arms with the same opponent lineup. Both use classic V9's ordinary
moves and incoming replies. Pinned V9 uses the robber forecast and neural
economic model with direct pricing.
Opponents support the same list except `planner`.

For V12, use `v12` (also `compact256` or `compact256-native`) as a focal arm or opponent. Add the following fields to the same manifest so every arm, including a V9 or V10 control, plays on the same public counteroffer table.

```json
"market_rules": "counteroffers-v1",
"clockwise_trade_replies": true,
"public_counter_terms": true,
"public_bank_and_discards": true
```

Set `COLONIST_COMPACT256_PACKAGE` to the verified, authorized Apple Silicon runtime before starting. Compact256 seats share one warm model session per evaluator process by default. Each seat has its own search state and random streams. A research process reuses its session across board blocks. Use `--workers 1` for one native session across the entire panel. Set `COLONIST_COMPACT256_TRANSPORT=isolated` to run the stock process-per-seat transport for comparison. The transport mode and warm host binary are part of the cache identity. Warm seat receipts label process-wide CPU time as `shared_process_cpu_seconds`. The intervals overlap across seats, so summing those values would double count work. The runner checks the pinned runtime at enrollment, around each board block, and before publishing the panel result. The cache binds the active market rules for each arm. [V12 runtime setup](../README.md#v12-compact256)

A local Lanzenbrecher Open Seat worker can join `opponent_lineup` as
`lanzenbrecher`. The cache binds its executable, checkpoint and search settings.
The worker uses upstream fair search with a full referee replica, and the
production market handles offers and settlements. [Setup and rules](../integrations/lanzenbrecher/README.md)

For discard comparisons, `v9` and `v9-discard-value` select the same policy. It scores
every feasible retained hand with V9's neural economic model. The optional
`v9-discard-search` also compares finalists at their next purchase opportunity.
Use `v9-discard-heuristic` for the preceding default. All three named presets
use the same production V9 market, robber forecast and purchase policy. Per-game rows for dynamic focal players report
`discard_latency_ms_mean` and `discard_latency_ms_p95` across the focal player's
individual discard actions. The sample count is `phase_counts.DISCARD` (zero if absent).
See the [discard policy study](experiments/v9-discards/README.md) for the frozen panel and results.
Use `neural-turn-credit-experimental` as a focal arm to run the published neural
weights in the same production market. Its cache entries bind the bundled tensors
and the installed ordinary-action prior. [Setup and example manifest](neural-policy.md)

The runner accepts named policies. Arbitrary neural checkpoints, decision-fork
screening, confidence intervals, shared-prefix simulation and automatic advancement
require separate tooling.

For settlement research, `v9-learned-contest` and its hand-written comparator
`v9-contested-site` use classic V9 moves with direct multi-offer pricing. Use
`v9-direct-price` for their matched baseline. An explicit opponent lineup can
include the tournament-trained human proxy `human-tournament-v2`. Dynamic V9
game rows record the turn, site and rival reach for each post-setup focal
settlement in `settlement_claims`. [Study](experiments/v9-learned-contests/README.md)

Select `v10` for the default individualized ladder and `v10-ladder` for the qualified plain ladder shipped in `v10.0.0`. Use `v9-discard-value` for the pinned benchmark. Each selector also works in an opponent seat. [V10 qualification and frozen games](experiments/v10-strength/QUALIFICATION.md)

Select `v10-ladder-forecast` to supply the ladder’s direct and premium offers with marginal seller forecasts. Across 72 matched development assignments, the plain ladder won 34 and the forecast ladder won 32. The predeclared rule retained the plain ladder as the `v10.0.0` release default. [Forecast-ladder comparison](experiments/v10-pr34-compare/REPORT.md)

The archived V10 pilot plays through this same evaluator. Select `v10-pilot` or `v10-stock-hands` for its three interventions, `v10-race` or `v10-race-solo` for late purchases, `v10-trade` or `v10-trade-cheap` for trading, and `v10-opening` or `v10-opening-economy` for second settlements. Each uses the pinned V9 base. Quote timing measures focal outgoing evaluations, including decisions to make no offer. A purchase after a settled deal counts at most once per focal proposer turn. [Matched manifests, data and results](experiments/v10/README.md)

An optional `"forecast": {"stride": 20}` field records separate observer replay tapes and evaluation labels in the shared cache. The archived study includes the original digest-checked blocks as `replay-cache.tar.gz`. [Forecast accuracy and original protocol](experiments/opponent-hand-forecast/REPORT.md)

Select `v10-hand-forecast` for the pilot with marginal seller forecasts, `v10-joint-hand-forecast` for the pilot with joint forecasts, or `v9-hand-forecast` for V9 with joint forecasts. Trackers use the selected seat’s own observable history. Existing checksummed manifests retain their source-bound selector meanings. [Marginal forecast study](experiments/v10-forecast-only/README.md) · [Joint forecast protocol](experiments/opponent-hand-forecast/live/PROTOCOL.md)
