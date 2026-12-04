# Strength study — validate-both-sides

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 8/32 | 14/32 | 8/32 | 30/96 | — | — | 0 | 75.69 / 26.57 |
| `combined` | 11/32 (+7/−4) | 23/32 (+10/−1) | 10/32 (+5/−3) | 44/96 | +14.6 [+6.2, +22.9] | 0.0084 | 0 | 78.20 / 31.10 |
| `fast` | 8/32 (+4/−4) | 19/32 (+8/−3) | 12/32 (+7/−3) | 39/96 | +9.4 [+0.0, +18.8] | 0.1231 | 0 | 73.05 / 29.95 |
| `fast-seller` | 6/32 (+1/−3) | 20/32 (+9/−3) | 11/32 (+7/−4) | 37/96 | +7.3 [-2.1, +16.7] | 0.2748 | 0 | 75.17 / 30.99 |
| `seller` | 8/32 (+4/−4) | 12/32 (+1/−3) | 10/32 (+4/−2) | 30/96 | +0.0 [-7.3, +7.3] | 1.0000 | 0 | 70.80 / 25.29 |
| `stratified-market` | 9/32 (+4/−3) | 21/32 (+8/−1) | 7/32 (+3/−4) | 37/96 | +7.3 [-3.1, +16.7] | 0.2694 | 0 | 77.17 / 29.38 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 8 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 8 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 8 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 144 distinct, checksummed four-game blocks. Archive SHA-256 is `f2564662be661ab75a4f5bfab7cf4c3d78ddbf9cb88da1155e11b1d80374c660`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
