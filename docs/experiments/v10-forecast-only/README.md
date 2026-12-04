# V10 with forecast hand inputs

On eight fresh confirmation boards, plain V10 won **9/32** with forecast hands and **6/32** with stock hands. The paired change in win rate was **+9.4 [+3.1, +18.8] percentage points** (95% whole-board bootstrap interval). The comparison gained 4 seat wins and lost 1. The superiority criterion was met.

Both arms used the released V10 outgoing-offer scoring. Only the focal hand estimates changed. Each faced three released V9 opponents in the production multi-offer market. Each layout rotated the focal player through all four seats. [Frozen protocol](PROTOCOL.md) · [Source, weights, engine and runtime](freeze.json)

| Phase | Boards | Stock wins/games | Forecast wins/games | Unresolved stock / forecast |
|---|---:|---:|---:|---:|
| Development | 1 | 0/4 | 0/4 | 0 / 0 |
| Confirmation | 8 | 6/32 | 9/32 | 0 / 0 |

All times below are milliseconds. Each game contributes its per-call mean or its 95th percentile. The p95 rows show the median of those game percentiles. The pooled row gives each quote call equal weight. Intervals resample the same eight boards in each arm, including all four seats, 10,000 times with seed 482911.

| Confirmation timing | Stock | Forecast | Paired change [95% interval] |
|---|---:|---:|---:|
| Mean outgoing quote | 22.33 | 12.60 | -9.73 [-12.45, -7.13] |
| Outgoing quote p95 | 68.36 | 37.86 | -30.50 [-42.91, -18.21] |
| Pooled outgoing quote | 22.85 | 12.79 | -10.06 [-13.42, -7.04] |
| Mean ordinary decision | 42.32 | 23.88 | -18.44 [-23.81, -13.36] |
| Ordinary decision p95 | 169.95 | 100.38 | -69.57 [-93.20, -41.88] |
| Tracker maintenance per game | 0.00 | 268.96 | +268.96 [+172.33, +379.86] |

The arms made 1,600 and 1,584 outgoing quote calls respectively, including calls that selected no offer. Their positions can diverge after a trade. The experiment establishes no latency equivalence.

The requested default uses forecast hands with the released V10 offer scorer. The selector identities, observer scope, and scoring regression checks are separate release checks. The earlier study of joint supplier scoring has its own frozen [results and timing](../opponent-hand-forecast/live/README.md). The previously measured 55.5% reduction in basket Brier score applies to those observer-only V9 histories. [Forecast benchmark](../opponent-hand-forecast/REPORT.md)

The [machine-readable summary](summary.json) includes board and seat outcomes and timing. The [original records](records/) contain all panel manifests, runner results, and scored blocks. From the repository root, verify and reproduce the report with `PYTHONPATH=src .venv/bin/python docs/experiments/v10-forecast-only/study.py verify`.
