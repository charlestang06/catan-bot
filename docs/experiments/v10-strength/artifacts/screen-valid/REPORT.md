# Strength study — screen-valid

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 3/12 | 7/12 | 2/12 | 12/36 | — | — | 0 | 34.23 / 11.36 |
| `growth` | 2/12 (+2/−3) | 5/12 (+2/−4) | 5/12 (+3/−0) | 12/36 | +0.0 [-16.7, +19.4] | 1.0000 | 0 | 32.15 / 9.24 |
| `growth-all` | 3/12 (+3/−3) | 6/12 (+3/−4) | 4/12 (+3/−1) | 13/36 | +2.8 [-16.7, +19.4] | 1.0000 | 0 | 43.76 / 16.62 |
| `production-tempo` | 3/12 (+2/−2) | 7/12 (+0/−0) | 3/12 (+1/−0) | 13/36 | +2.8 [-5.6, +11.1] | 1.0000 | 0 | 27.02 / 8.89 |
| `recipe` | 4/12 (+1/−0) | 7/12 (+0/−0) | 4/12 (+2/−0) | 15/36 | +8.3 [+2.8, +13.9] | 0.2500 | 0 | 37.45 / 13.38 |
| `recipe-all` | 5/12 (+3/−1) | 7/12 (+0/−0) | 6/12 (+4/−0) | 18/36 | +16.7 [+2.8, +30.6] | 0.1875 | 0 | 34.42 / 12.71 |
| `reserved` | 4/12 (+3/−2) | 7/12 (+0/−0) | 4/12 (+2/−0) | 15/36 | +8.3 [-2.8, +22.2] | 0.5000 | 0 | 47.76 / 16.34 |
| `spend` | 4/12 (+1/−0) | 7/12 (+0/−0) | 3/12 (+1/−0) | 14/36 | +5.6 [+0.0, +11.1] | 0.5000 | 0 | 38.05 / 13.80 |
| `tempo` | 2/12 (+1/−2) | 7/12 (+0/−0) | 3/12 (+1/−0) | 12/36 | +0.0 [-8.3, +11.1] | 1.0000 | 0 | 41.73 / 15.92 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 3 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 3 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 3 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 81 distinct, checksummed four-game blocks. Archive SHA-256 is `f0c223241e79aa48991bed8a3adf83c6308e9482b4f20eb45b49d9396abd2dfd`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
