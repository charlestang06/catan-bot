# Strength study — screen4

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 7/20 | 8/20 | 2/20 | 17/60 | — | — | 0 | 35.92 / 14.54 |
| `city` | 6/20 (+1/−2) | 9/20 (+1/−0) | 4/20 (+2/−0) | 19/60 | +3.3 [-5.0, +11.7] | 0.7500 | 0 | 54.63 / 18.27 |
| `combined` | 6/20 (+3/−4) | 8/20 (+4/−4) | 7/20 (+6/−1) | 21/60 | +6.7 [-8.3, +20.0] | 0.5605 | 0 | 80.85 / 25.16 |
| `full` | 3/20 (+1/−5) | 11/20 (+6/−3) | 4/20 (+3/−1) | 18/60 | +1.7 [-11.7, +16.7] | 1.0000 | 0 | 74.52 / 28.70 |
| `opening` | 5/20 (+3/−5) | 10/20 (+5/−3) | 4/20 (+2/−0) | 19/60 | +3.3 [-11.7, +18.3] | 0.8438 | 0 | 58.13 / 17.96 |
| `rush` | 6/20 (+4/−5) | 10/20 (+5/−3) | 2/20 (+1/−1) | 18/60 | +1.7 [-18.3, +20.0] | 1.0000 | 0 | 38.08 / 11.36 |
| `seller` | 6/20 (+2/−3) | 11/20 (+3/−0) | 6/20 (+5/−1) | 23/60 | +10.0 [-1.7, +21.7] | 0.2461 | 0 | 69.61 / 23.67 |
| `stratified` | 8/20 (+4/−3) | 6/20 (+1/−3) | 7/20 (+5/−0) | 21/60 | +6.7 [-6.7, +20.0] | 0.5310 | 0 | 42.09 / 14.68 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 5 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 5 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 5 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 120 distinct, checksummed four-game blocks. Archive SHA-256 is `d747e8c2ca79d6888739997ef77f068ef1ad46afef4ed6d130cb9f34870aa06a`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
