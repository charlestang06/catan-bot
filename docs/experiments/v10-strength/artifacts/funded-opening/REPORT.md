# Strength study — funded-opening

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 3/12 | 7/12 | 7/12 | 17/36 | — | — | 0 | 64.94 / 26.72 |
| `fast` | 1/12 (+0/−2) | 8/12 (+1/−0) | 6/12 (+2/−3) | 15/36 | -5.6 [-16.7, +5.6] | 0.7500 | 0 | 64.70 / 27.17 |
| `funded` | 4/12 (+1/−0) | 7/12 (+0/−0) | 7/12 (+0/−0) | 18/36 | +2.8 [+0.0, +8.3] | 1.0000 | 0 | 68.00 / 23.54 |
| `funded-market` | 1/12 (+0/−2) | 8/12 (+1/−0) | 6/12 (+2/−3) | 15/36 | -5.6 [-16.7, +5.6] | 0.7500 | 0 | 62.89 / 31.85 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 3 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 3 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 3 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 36 distinct, checksummed four-game blocks. Archive SHA-256 is `a058a85b56118e8822847d583ffcd71a07877b9d68566975c5d6ab70dfd5845f`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
