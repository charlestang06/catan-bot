# Strength study — ladder-validation

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 8/32 | 14/32 | 8/32 | 30/96 | — | — | 0 | 75.69 / 26.57 |
| `fast` | 8/32 (+4/−4) | 19/32 (+8/−3) | 12/32 (+7/−3) | 39/96 | +9.4 [+0.0, +18.8] | 0.1231 | 0 | 73.05 / 29.95 |
| `ladder` | 9/32 (+5/−4) | 21/32 (+10/−3) | 15/32 (+11/−4) | 45/96 | +15.6 [+7.3, +24.0] | 0.0089 | 0 | 57.97 / 26.43 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 8 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 8 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 8 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 72 distinct, checksummed four-game blocks. Archive SHA-256 is `1c2a6e14ee08ca2453cd75b877961dad6a51f4ac776a7ec1a4d46f1e58370953`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
