# Strength study — validate

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 11/40 | 17/40 | 14/40 | 42/120 | — | — | 0 | 18.09 / 3.31 |
| `army` | 11/40 (+5/−5) | 18/40 (+3/−2) | 12/40 (+5/−7) | 41/120 | -0.8 [-5.8, +4.2] | 1.0000 | 0 | 21.41 / 4.28 |
| `next-seller` | 10/40 (+3/−4) | 20/40 (+7/−4) | 12/40 (+4/−6) | 42/120 | +0.0 [-7.5, +7.5] | 1.0000 | 0 | 23.56 / 4.87 |
| `recipe-all` | 10/40 (+4/−5) | 16/40 (+4/−5) | 14/40 (+4/−4) | 40/120 | -1.7 [-10.8, +6.7] | 0.8601 | 0 | 20.13 / 4.37 |
| `recipe-army` | 9/40 (+5/−7) | 19/40 (+5/−3) | 13/40 (+6/−7) | 41/120 | -0.8 [-7.5, +5.0] | 1.0000 | 0 | 26.82 / 6.03 |
| `recipe-army-seller` | 8/40 (+5/−8) | 16/40 (+5/−6) | 8/40 (+2/−8) | 32/120 | -8.3 [-16.7, +0.0] | 0.1109 | 0 | 31.49 / 7.98 |
| `recipe-army-tempo` | 10/40 (+5/−6) | 23/40 (+9/−3) | 10/40 (+3/−7) | 43/120 | +0.8 [-6.7, +8.3] | 1.0000 | 0 | 27.23 / 7.21 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 10 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 10 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 10 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 210 distinct, checksummed four-game blocks. Archive SHA-256 is `ea0ed41004310990ed19d0cae4b0ff843678ded6611c333c87aa62ad1435238b`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
