# Resource-hand forecasts in live trades

This archived experiment used the selectors `v9-hand-forecast` and `v10-hand-forecast` at commit `2cd1162f`. On current main, select `v10-joint-hand-forecast` to play the V10 variant measured here. The current V10 default uses the improved estimates with its original scoring rules. [Current V10 results](../../v10-forecast-only/README.md)

Each seated trader keeps its own estimate of the other hands. It uses weighted probabilities to choose a price and decide which opponents to invite, including cases where several invitees might hold the same scarce card. This adds no neural-network forward pass.

The combined tracker reduced the held-out, named-opponent basket Brier score from 0.018188 to 0.008095 in stock V9 histories. [Forecast accuracy, ablations and calibration](../REPORT.md)

The V10 rows in this study compare the original pilot (`v10-pilot` or `v10-stock-hands`) with `v10-joint-hand-forecast`. The marginal-forecast pilot has its own study, and the qualified sequential price ladder is available as `v10-ladder`. [Marginal forecast study](../../v10-forecast-only/README.md) · [Ladder qualification](../../v10-strength/QUALIFICATION.md)

## Playing results

Each comparison rotated the focal trader through every seat on the same boards against three released V9 opponents. The production evaluator ran the ordinary multi-offer market with a 4,000-step cap. V10 used the first eight of the twelve V9 boards. Changes are candidate minus incumbent. The 95% intervals resample whole boards together with their four seats 10,000 times. [Frozen protocol](PROTOCOL.md) · [Confirmation source and weights](freeze.json)

| Focal policy | Boards | Stock wins | Forecast wins | Gained / lost | Change in win rate, percentage points [95% interval] | Unresolved games |
|---|---:|---:|---:|---:|---:|---:|
| V9 | 12 | 9/48 | 7/48 | 3 / 5 | -4.2 [-18.8, +8.3] | 0 |
| V10 | 8 | 6/32 | 4/32 | 1 / 3 | -6.2 [-21.9, +6.2] | 0 |

Neither joint-scoring variant met the predeclared threshold for changing its default. The matched boards allow both playing-strength gains and losses within the reported intervals.

On the two development boards all 32 games completed. Each forecast seat recorded hand updates and supplied them to its trader. Two historical stock V9 fixtures also reproduced their original outcomes, game lengths and offer counts after the planner seed compatibility fix. [Development records](records/development/results.json)

## Time spent on forecasts and trades

In a separate serial replay of identical positions, one opponent and one basket took 0.0523 ms with the stock sampler and 0.0169 ms with the joint tracker. A batch covering all three opponents and 25 baskets took 0.2812 and 0.1229 ms. Amortized forecast work per frame, including updates, fell from 0.751 to 0.564 ms. [Serial timing method and intervals](../LATENCY.md)

A live outgoing quote also evaluates purchases, prices baskets and ranks invitees. The table gives equal weight to each game. Each game contributes its mean time per call or its 95th percentile. The p95 rows report the median of those per-game percentiles. Tracker maintenance includes event updates and hand snapshots for the forecast seat alongside the stock ledger. Times are milliseconds, measured on an arm64 Mac using Python 3.13.2. The two confirmation panels ran concurrently with three workers each. Arms were assigned in manifest order. Processor load and differences in the positions reached can both affect the full-game timings.

| Timing | V9 stock | V9 forecast | V9 change [95% interval] | V10 stock | V10 forecast | V10 change [95% interval] |
|---|---:|---:|---:|---:|---:|---:|
| Mean outgoing quote | 11.18 | 8.22 | -2.96 [-5.49, -0.55] | 15.22 | 15.16 | -0.06 [-0.96, +1.01] |
| Outgoing quote p95 | 35.40 | 25.06 | -10.34 [-14.77, -7.40] | 44.88 | 44.99 | +0.10 [-7.73, +3.56] |
| Mean ordinary decision | 25.81 | 19.53 | -6.28 [-8.43, -4.22] | 28.72 | 25.34 | -3.39 [-5.10, -1.49] |
| Ordinary decision p95 | 98.79 | 68.79 | -29.99 [-45.26, -12.63] | 113.24 | 103.82 | -9.42 [-22.65, +0.77] |
| Additional tracker time per game | 0.00 | 178.75 | +178.75 [+143.30, +213.63] | 0.00 | 185.91 | +185.91 [+141.36, +235.02] |

V9 chose an outgoing offer 2.96 ms faster on average in these games. For V10, the interval for the difference spans about 1 ms in either direction. Maintaining and querying the additional ledger cost approximately 0.18 seconds over a game.

The machine-readable summary also gives call-weighted quote means, total calls, offers and deals, cumulative decision and quote time, whole-game times, and the paired results for each board. [Summary](summary.json) · [V9 records](records/final-confirmation/results.json) · [V10 records](records/final-v10-confirmation/results.json)

## Playing and reproduction

In desktop Practice, run `./integrations/jsettlers/play.sh --v9-hand-forecast` or `./integrations/jsettlers/play.sh --v10-joint-hand-forecast`. In the simulator, run `uv run colonist-rl simulate --candidate v9-hand-forecast --baseline v9-discard-value --games 4`, substituting `v10-joint-hand-forecast` to select the V10 policy measured here.

In two completed native Practice games, the verifier matched every submitted offer to a forecast trace (50 V9 and 96 V10). All eight workers used their selected policies, with zero worker fallbacks. A worker can rebuild its estimate from that seat’s known cards and public bounds when messages leave its accounting inconsistent. This can lose evidence. The largest cumulative counts observed at a submitted quote were four for V9 and seven for V10. The accuracy panel used simulator histories. [Native verifier, receipts and journals](NATIVE.md)

To reproduce the game tables from the archived blocks, run these commands from the repository root with the project environment installed.

```sh
study=docs/experiments/opponent-hand-forecast/live
out=$(mktemp -d)
mkdir "$out/cache"
tar -xzf "$study/game-cache.tar.gz" -C "$out/cache"
PYTHONPATH=src .venv/bin/python "$study/analyze.py" --cache "$out/cache" \
  --panels "$study/records/development" "$study/records/final-confirmation" \
  "$study/records/final-v10-confirmation" --output "$out/summary.json"
cmp "$study/summary.json" "$out/summary.json"
```

To replay the original confirmation games, use the frozen source at `2cd1162f` with the locked environment and a fresh cache. The runner binds the engine, Python environment, package sources, weights and seed. New timings vary. The development run differs from this source only in the offline training loader `scaling_study.py`, which was still at its `9be85a09` version during development.

```sh
export PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$out/frozen"
git archive 2cd1162f src pyproject.toml | tar -x -C "$out/frozen"
for panel in confirmation v10-confirmation; do
  PYTHONPATH="$out/frozen/src" .venv/bin/python -m colonist_rl.v9_research \
    --manifest "$study/$panel.json" --output "$out/fresh-$panel" \
    --cache "$out/fresh-cache" --workers 3
done
```
