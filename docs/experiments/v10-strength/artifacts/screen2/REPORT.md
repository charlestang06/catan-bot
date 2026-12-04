# Strength study — screen2

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 3/12 | 3/12 | 4/12 | 10/36 | — | — | 0 | 25.46 / 5.68 |
| `army` | 5/12 (+4/−2) | 5/12 (+2/−0) | 5/12 (+2/−1) | 15/36 | +13.9 [+0.0, +30.6] | 0.2500 | 0 | 24.90 / 7.14 |
| `early-reserved` | 3/12 (+2/−2) | 1/12 (+0/−2) | 3/12 (+1/−2) | 7/36 | -8.3 [-19.4, +2.8] | 0.3750 | 0 | 21.34 / 4.77 |
| `expert` | 3/12 (+2/−2) | 3/12 (+2/−2) | 6/12 (+3/−1) | 12/36 | +5.6 [-8.3, +19.4] | 0.7500 | 0 | 21.96 / 5.36 |
| `expert-army` | 3/12 (+2/−2) | 6/12 (+4/−1) | 5/12 (+3/−2) | 14/36 | +11.1 [-2.8, +25.0] | 0.3594 | 0 | 26.53 / 5.90 |
| `liquid` | 4/12 (+2/−1) | 3/12 (+0/−0) | 5/12 (+3/−2) | 12/36 | +5.6 [-5.6, +19.4] | 0.7500 | 0 | 21.56 / 6.44 |
| `next-seller` | 7/12 (+4/−0) | 2/12 (+0/−1) | 4/12 (+0/−0) | 13/36 | +8.3 [+2.8, +13.9] | 0.5000 | 0 | 22.59 / 7.06 |
| `pressure` | 4/12 (+1/−0) | 3/12 (+0/−0) | 3/12 (+0/−1) | 10/36 | +0.0 [-5.6, +5.6] | 1.0000 | 0 | 21.78 / 4.02 |
| `surplus` | 6/12 (+3/−0) | 3/12 (+1/−1) | 4/12 (+1/−1) | 13/36 | +8.3 [-5.6, +22.2] | 0.5312 | 0 | 23.69 / 7.81 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 3 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 3 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 3 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 81 distinct, checksummed four-game blocks. Archive SHA-256 is `a7d091db2021e351a9d88d2970ab9e4ea26b2043da7f33233e6f42e638e131c0`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
