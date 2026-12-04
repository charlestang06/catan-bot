# Strength study — screen3

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 6/20 | 10/20 | 4/20 | 20/60 | — | — | 0 | 39.09 / 13.86 |
| `adaptive` | 7/20 (+3/−2) | 14/20 (+5/−1) | 10/20 (+6/−0) | 31/60 | +18.3 [+5.0, +31.7] | 0.0488 | 0 | 112.44 / 68.16 |
| `combined` | 7/20 (+5/−4) | 14/20 (+6/−2) | 9/20 (+7/−2) | 30/60 | +16.7 [+0.0, +33.3] | 0.1250 | 0 | 47.47 / 25.19 |
| `frontier` | 4/20 (+1/−3) | 12/20 (+4/−2) | 5/20 (+4/−3) | 21/60 | +1.7 [-10.0, +13.3] | 1.0000 | 0 | 103.00 / 30.23 |
| `table` | 5/20 (+2/−3) | 11/20 (+1/−0) | 5/20 (+1/−0) | 21/60 | +1.7 [-3.3, +6.7] | 1.0000 | 0 | 48.51 / 22.60 |
| `table-adaptive` | 4/20 (+2/−4) | 15/20 (+6/−1) | 11/20 (+7/−0) | 30/60 | +16.7 [+3.3, +30.0] | 0.1133 | 0 | 116.39 / 57.21 |
| `table-frontier-army` | 5/20 (+4/−5) | 15/20 (+7/−2) | 8/20 (+7/−3) | 28/60 | +13.3 [+1.7, +25.0] | 0.1406 | 0 | 49.93 / 14.66 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 5 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 5 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 5 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 105 distinct, checksummed four-game blocks. Archive SHA-256 is `15fdfedd06e59759f0a43a9b8ade80a93243b37db4b8362d31ba17d67bac4e40`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
