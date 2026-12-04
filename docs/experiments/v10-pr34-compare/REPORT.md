# Forecast hand estimates on the qualified price ladder

The forecast ladder won 32/72 and the plain ladder won 34/72. Switching to forecast hands gained 9 wins and lost 11, a paired difference of -2.78 percentage points (95% board interval -16.67 to +11.11, exact p = 0.8606). The forecast ladder did not pass the prespecified development screen.

The production runner played every policy in all four focal seats on each of 18 fresh boards. Six boards used three pinned V9 opponents, six used the mixed field and six used the tournament-trained proxy field. These are independent physical boards with paired seat rotations. All policies use the same 4,000-step limit.

| Field | Pinned V9 | Plain ladder | PR34 marginal pilot | Forecast ladder |
| --- | ---: | ---: | ---: | ---: |
| strong | 7/24 | 6/24 | 12/24 | 8/24 |
| mixed | 15/24 | 19/24 | 14/24 | 14/24 |
| human-style | 7/24 | 9/24 | 6/24 | 10/24 |
| All fields | 29/72 | 34/72 | 32/72 | 32/72 |

## Matched outcomes

Each contrast follows the listed order. A gain is a win in the first arm and a loss in the second on the same board and focal seat. The 95% percentile interval resamples complete boards within opponent fields. The exact two-sided sign-flip test reverses each whole board’s net winning-seat change.

| Field | Contrast | Gained / lost | Difference, pp | 95% interval, pp | Exact p |
| --- | --- | ---: | ---: | ---: | ---: |
| All fields | Forecast ladder minus Plain ladder | 9 / 11 | -2.78 | -16.67 to +11.11 | 0.8606 |
| All fields | Forecast ladder minus PR34 marginal pilot | 12 / 12 | +0.00 | -12.50 to +13.89 | 1.0000 |
| All fields | Forecast ladder minus Pinned V9 | 18 / 15 | +4.17 | -12.50 to +19.44 | 0.7489 |
| All fields | Plain ladder minus PR34 marginal pilot | 13 / 11 | +2.78 | -6.94 to +13.89 | 0.8521 |
| All fields | Plain ladder minus Pinned V9 | 17 / 12 | +6.94 | -8.33 to +19.44 | 0.4727 |
| All fields | PR34 marginal pilot minus Pinned V9 | 18 / 15 | +4.17 | -9.72 to +18.06 | 0.7288 |
| strong | Forecast ladder minus Plain ladder | 4 / 2 | +8.33 | -12.50 to +29.17 | 0.7500 |
| strong | Forecast ladder minus PR34 marginal pilot | 2 / 6 | -16.67 | -37.50 to +4.17 | 0.3750 |
| strong | Forecast ladder minus Pinned V9 | 6 / 5 | +4.17 | -16.67 to +29.17 | 1.0000 |
| strong | Plain ladder minus PR34 marginal pilot | 2 / 8 | -25.00 | -50.00 to +0.00 | 0.1875 |
| strong | Plain ladder minus Pinned V9 | 5 / 6 | -4.17 | -25.00 to +12.50 | 1.0000 |
| strong | PR34 marginal pilot minus Pinned V9 | 8 / 3 | +20.83 | +0.00 to +37.50 | 0.1875 |
| mixed | Forecast ladder minus Plain ladder | 2 / 7 | -20.83 | -50.00 to +4.17 | 0.3750 |
| mixed | Forecast ladder minus PR34 marginal pilot | 4 / 4 | +0.00 | -16.67 to +16.67 | 1.0000 |
| mixed | Forecast ladder minus Pinned V9 | 4 / 5 | -4.17 | -29.17 to +20.83 | 1.0000 |
| mixed | Plain ladder minus PR34 marginal pilot | 7 / 2 | +20.83 | +8.33 to +33.33 | 0.1250 |
| mixed | Plain ladder minus Pinned V9 | 5 / 1 | +16.67 | +4.17 to +33.33 | 0.2500 |
| mixed | PR34 marginal pilot minus Pinned V9 | 5 / 6 | -4.17 | -20.83 to +20.83 | 1.0000 |
| human-style | Forecast ladder minus Plain ladder | 3 / 2 | +4.17 | -16.67 to +25.00 | 1.0000 |
| human-style | Forecast ladder minus PR34 marginal pilot | 6 / 2 | +16.67 | -4.17 to +41.67 | 0.5000 |
| human-style | Forecast ladder minus Pinned V9 | 8 / 5 | +12.50 | -25.00 to +37.50 | 0.6562 |
| human-style | Plain ladder minus PR34 marginal pilot | 4 / 1 | +12.50 | +0.00 to +29.17 | 0.5000 |
| human-style | Plain ladder minus Pinned V9 | 7 / 5 | +8.33 | -29.17 to +37.50 | 0.8750 |
| human-style | PR34 marginal pilot minus Pinned V9 | 5 / 6 | -4.17 | -37.50 to +25.00 | 1.0000 |

## Timing and market activity

Decision and quote columns are medians of each game’s focal 95th-percentile call time. Gameplay measures the complete four-seat game. Tracker time covers its updates, market events and snapshots. Tracker work can occur during other measured operations.

| Policy | Decision p95, ms | Quote p95, ms | Gameplay, seconds | Tracker, ms/game | Tracker share | Mean final VP | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pinned V9 | 74.93 | 25.49 | 8.55 | — | — | 7.90 | 0 |
| Plain ladder | 84.22 | 35.52 | 8.89 | — | — | 8.35 | 0 |
| PR34 marginal pilot | 69.40 | 29.26 | 6.92 | 145.2 | 2.0% | 8.21 | 0 |
| Forecast ladder | 48.54 | 22.06 | 5.69 | 108.1 | 1.8% | 8.17 | 0 |

| Policy | Submitted offers | Settled | Fill rate | Cards paid per acquired | Net outgoing-trade cards/game |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pinned V9 | 1952 | 659 | 33.8% | 1.268 | -2.653 |
| Plain ladder | 2774 | 776 | 28.0% | 0.825 | +2.847 |
| PR34 marginal pilot | 1878 | 638 | 34.0% | 1.141 | -1.375 |
| Forecast ladder | 2737 | 784 | 28.6% | 0.816 | +3.042 |

## Decision and provenance

The fixed screening rule required all games to resolve, a pooled advantage of at least five percentage points over the plain ladder, at least as many wins as the pilot and pinned V9, and decision and quote timing each within twice pinned V9. Exact p-values and intervals are descriptive at this stage. The predeclared next-stage requirement for an advancing candidate uses fresh boards and α = 0.01 against both controls.

| Condition | Met |
| --- | --- |
| completed every arm | Yes |
| primary gain | No |
| pilot win floor | Yes |
| v9 win floor | Yes |
| decision latency | Yes |
| quote latency | Yes |

Source commit `a557dbf9654178d6b7f5edf34b9dd8a517d32a20`. The pre-play freeze is `0000d28e90a8ca6e63d7010dcd32a673fe2db0a5`, with runtime source `04768ac6902b835a7d2f85976f970cb91843b0a95f72a3d9b062b8f0978e59f1`. All 72 four-seat game packets and six runner manifest/results packets are preserved. Individual seats of one board share board-level randomness. Each field has six independent boards. The comparison measures simulated play against the named opponents. [Design](design.json) · [Frozen runtime and selectors](protocol.json) · [Prespecified screening rule](screening-rule.json) · [Statistics and per-field timing](summary.json) · [Original game packets](receipts.tar.gz)

To reproduce from the repository’s pinned environment, extract the receipt archive to a fresh directory and use the study script.

```sh
export PYTHONPATH=src PYTHONHASHSEED=917406 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
study=docs/experiments/v10-pr34-compare
mkdir -p runs/verify-forecast-ladder
tar -xzf "$study/receipts.tar.gz" -C runs/verify-forecast-ladder
.venv/bin/python "$study/report.py" runs/verify-forecast-ladder/records runs/verify-forecast-ladder/cache --output runs/verify-forecast-ladder/report
```
