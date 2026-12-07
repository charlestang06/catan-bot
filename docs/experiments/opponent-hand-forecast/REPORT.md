# Opponent hand forecasts: frozen confirmation

[Restore the original evidence files](../../../research/archives.md) before running archived commands that read them.

The preselected combined tracker reduced named-opponent fixed-basket Brier score from **0.018188 to 0.008095** (**55.5% lower**). The paired board change was **-0.010093 [-0.011475, -0.008794]**. Lower is better. The result meets the predeclared accuracy criterion.

Confirmation used **12 unseen boards, 48 seat games, 0 unresolved games**. Development used three disjoint boards and 12 seat games. The finalist and all diagnostic arms were frozen in [SELECTION.json](SELECTION.json) before confirmation collection/scoring. No holdout-driven reselection occurred.

## Which evidence helped on unseen boards

Scores below give every board equal weight. Intervals resample whole boards, preserving all seats, events, opponents and probes together (10,000 paired bootstrap draws, seed 482911). The finalist-versus-production comparison is the single confirmatory test. Component intervals are predeclared diagnostics, unadjusted for multiple comparisons.

| Tracker | Fixed-basket Brier | Change versus production [95% CI] |
|---|---:|---:|
| production8 | 0.018188 | — |
| joint | 0.016060 | -0.002127 [-0.002955, -0.001256] |
| disclosure8 | 0.014010 | -0.004178 [-0.005123, -0.003314] |
| disclosure_joint | 0.012561 | -0.005627 [-0.006918, -0.004270] |
| strategic_joint | 0.012980 | -0.005207 [-0.006242, -0.004153] |
| behavior_joint | 0.013697 | -0.004491 [-0.005452, -0.003479] |
| disclosure_strategic | 0.009857 | -0.008331 [-0.009773, -0.007064] |
| disclosure_behavior | 0.010759 | -0.007429 [-0.008647, -0.006090] |
| all | 0.008095 | -0.010093 [-0.011475, -0.008794] |

| Isolated addition | Paired Brier change [95% CI] |
|---|---:|
| Use existing weighted joint posterior | -0.002127 [-0.002955, -0.001256] |
| Persist disclosures, keep bounded sampler | -0.004178 [-0.005123, -0.003314] |
| Persist disclosures on joint posterior | -0.003500 [-0.004497, -0.002618] |
| Strategic discards on joint posterior | -0.003080 [-0.003861, -0.002271] |
| Soft offers/replies and willingness on joint posterior | -0.002363 [-0.002877, -0.001904] |
| Add strategic discards to disclosure + behavior | -0.002664 [-0.003348, -0.001996] |
| Add behavior to disclosure + strategic discards | -0.001762 [-0.002182, -0.001363] |

A negative point estimate with an interval crossing zero is suggestive, not a resolved component gain. The frozen finalist is the development-selected combined tracker; confirmation does not reselect among arms or establish an optimum over all possible trackers.

## Secondary forecasts and event slices

| Metric | Production | Finalist | Paired change [95% CI] |
|---|---:|---:|---:|
| composition_mse | 0.060336 | 0.026153 | -0.034183 [-0.039838, -0.028826] |
| any_opponent_brier | 0.019709 | 0.007555 | -0.012154 [-0.013912, -0.010486] |
| offer_brier | 0.029691 | 0.012176 | -0.017515 [-0.020148, -0.014828] |
| invited_any_brier | 0.018559 | 0.005754 | -0.012805 [-0.014826, -0.010906] |
| after_hidden_discard_brier | 0.090513 | 0.028056 | -0.062458 [-0.067760, -0.057065] |
| after_unsuccessful_offer_brier | 0.017301 | 0.007554 | -0.009747 [-0.010903, -0.008634] |

Composition is mean squared error in card counts. Fixed-probe union asks whether any of the three opponents can supply the basket. Offer metrics use the actual requested basket and invited opponents (excluding the observer). Hidden-discard rows score the discarding opponent immediately after each concealed card removal; unsuccessful-offer rows score all opponents at no-partner closure, after the explicit replies have arrived.

| Resource composition MSE | Production | Finalist |
|---|---:|---:|
| WOOD | 0.060979 | 0.023579 |
| BRICK | 0.049844 | 0.022043 |
| SHEEP | 0.075615 | 0.036042 |
| WHEAT | 0.063480 | 0.026963 |
| ORE | 0.051764 | 0.022138 |

## Calibration and latency

Pooled ten-bin ECE: production **0.004759**, finalist **0.002210**. Calibration rows contain the bin count, average predicted supply probability and observed supply frequency; bins differ in membership by tracker.

| Probability bin | Production n / prediction / frequency | Finalist n / prediction / frequency |
|---|---:|---:|
| 0.0–0.1 | 3285494 / 0.0000 / 0.0001 | 3397441 / 0.0006 / 0.0003 |
| 0.1–0.2 | 48557 / 0.1674 / 0.1651 | 32537 / 0.1503 / 0.1322 |
| 0.2–0.3 | 49856 / 0.2508 / 0.2734 | 27729 / 0.2481 / 0.2134 |
| 0.3–0.4 | 99357 / 0.3457 / 0.3787 | 26195 / 0.3458 / 0.3498 |
| 0.4–0.5 | 9574 / 0.4147 / 0.3951 | 22284 / 0.4509 / 0.4501 |
| 0.5–0.6 | 119184 / 0.5019 / 0.5764 | 25634 / 0.5407 / 0.5773 |
| 0.6–0.7 | 58201 / 0.6404 / 0.7208 | 26487 / 0.6513 / 0.7342 |
| 0.7–0.8 | 32409 / 0.7488 / 0.8607 | 27420 / 0.7506 / 0.8290 |
| 0.8–0.9 | 14576 / 0.8451 / 0.9084 | 32319 / 0.8484 / 0.9083 |
| 0.9–1.0 | 1160192 / 1.0000 / 0.9999 | 1259354 / 0.9986 / 0.9993 |

| Replay latency, mean milliseconds | Production | Finalist |
|---|---:|---:|
| update_ms | 0.3262 | 0.2491 |
| predict_ms | 0.9756 | 0.3997 |

These are wall-clock replay measurements with four board workers, excluding gameplay, tape collection, label scoring and public-context construction. Production prediction timing uses saved bounded hands and therefore excludes their original generation cost. Prediction timing covers all 25 fixed baskets for all opponents, their union, resource means and any applicable offer probes; update timing is per observer event, prediction timing per sampled observer frame. Shared utility caches and fixed variant order make these descriptive latency estimates, not a controlled production speed comparison.

## Audit and limits

The confirmation primary metric contains 4,877,400 named-opponent/probe forecasts. Mean particle rejuvenations per game (sum across four observers): production 0.250, finalist 0.042. Rejuvenation preserves conservative public bounds but can lose posterior detail.

All joint-baseline forecasts match the stock observer ledger within 1e-8 at every recorded fixed probe. Replay takes public deltas, per-observer steal/discard redactions, public totals, and only that observer’s own hand. Stock policies alone choose gameplay. Changing all evaluation labels in the information-isolation test leaves subsequent predictions unchanged. Unanswered invitees stay separate from explicit refusals; neither silence nor a soft refusal becomes a hard absence constraint.

The study uses stock-V9 synthetic public-market histories, with market posts/replies treated as public. Strategic discards use the public heuristic recipe utility and a 20% random-card fallback; behavior is an approximate utility/willingness model. Results do not establish accuracy against humans or other policies, late-game populations absent from these histories, or improved playing strength. Only one particle seed per board/observer was used. Whole-board intervals capture board variation, not an additional independent particle-seed variance experiment. Offer-triggered frames are common in this event-weighted protocol, so the primary metric should not be interpreted as a uniformly sampled wall-clock game state.

## Reproduction

From the repository root, unpack the archived histories into a fresh directory
under `runs/`. Each panel lists its cache keys. The scorer verifies each cached
payload and scores all nine trackers on those histories.

```sh
study=docs/experiments/opponent-hand-forecast
mkdir -p runs
out=$(mktemp -d runs/hand-forecast-replay.XXXXXX)
mkdir "$out/cache"
tar -xzf "$study/replay-cache.tar.gz" -C "$out/cache"

OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python \
  -m colonist_rl.hand_forecast_benchmark --panel "$study/development-panel" \
  --cache "$out/cache" --output "$out/development-results.json"

OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python \
  -m colonist_rl.hand_forecast_benchmark --panel "$study/confirmation-panel" \
  --cache "$out/cache" --output "$out/confirmation-results.json" --workers 4
```

Compare the accuracy metrics under `$out` with the published
[development results](development-results.json) and
[confirmation results](confirmation-results.json). Wall-clock timings reflect
the machine and workload of each run. The scorer records the local source hashes
in its output. The archived [development code](development-source/) and
[confirmation code](confirmation-source/) preserve the original versions.
To regenerate the published report from its committed results, run
`.venv/bin/python tools/report_hand_forecast.py`.

To **collect new histories** with the installed policy and engine, use the
same shell variables and fresh output paths below. This creates two new panels
bound to the current package, weights and runtime. The published accuracy
comparison uses the archived tapes above.

```sh
for split in development confirmation; do
  PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python \
    -m colonist_rl.v9_research --manifest "$study/$split.json" \
    --output "$out/new-$split-panel" --cache "$out/new-cache" --workers 4
done
```

The live trading study measures how forecast-based decisions affect playing
strength and inference time. [Live comparisons](live/README.md)
