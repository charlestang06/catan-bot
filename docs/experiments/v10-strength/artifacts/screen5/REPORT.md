# Strength study — screen5

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 6/20 | 9/20 | 5/20 | 20/60 | — | — | 0 | 84.25 / 27.61 |
| `fast` | 5/20 (+2/−3) | 13/20 (+6/−2) | 5/20 (+3/−3) | 23/60 | +5.0 [-3.3, +13.3] | 0.5625 | 0 | 82.52 / 33.47 |
| `fast-finish` | 6/20 (+2/−2) | 8/20 (+4/−5) | 6/20 (+3/−2) | 20/60 | +0.0 [-8.3, +8.3] | 1.0000 | 0 | 111.78 / 32.06 |
| `fast-rollouts` | 5/20 (+2/−3) | 13/20 (+6/−2) | 5/20 (+3/−3) | 23/60 | +5.0 [-3.3, +13.3] | 0.5625 | 0 | 88.56 / 34.85 |
| `finish` | 5/20 (+2/−3) | 10/20 (+4/−3) | 4/20 (+3/−4) | 19/60 | -1.7 [-15.0, +10.0] | 1.0000 | 0 | 109.86 / 27.30 |
| `ladder` | 5/20 (+2/−3) | 14/20 (+6/−1) | 7/20 (+3/−1) | 26/60 | +10.0 [+0.0, +18.3] | 0.1826 | 0 | 88.16 / 39.81 |
| `portfolio` | 7/20 (+2/−1) | 11/20 (+4/−2) | 6/20 (+3/−2) | 24/60 | +6.7 [-3.3, +16.7] | 0.3594 | 0 | 83.59 / 34.61 |
| `rollouts` | 6/20 (+0/−0) | 9/20 (+0/−0) | 4/20 (+0/−1) | 19/60 | -1.7 [-5.0, +0.0] | 1.0000 | 0 | 82.48 / 30.22 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 5 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 5 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 5 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 120 distinct, checksummed four-game blocks. Archive SHA-256 is `9eef35977fff44da2e9a6f9cafb00428f52698e04b6d2c5127d13e19f9b85fb3`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
