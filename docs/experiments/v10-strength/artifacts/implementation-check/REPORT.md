# Strength study — implementation-check

Smoke panels check that the runner and policies can finish games. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 2/8 | 5/8 | 1/8 | 8/24 | — | — | 0 | 89.44 / 33.79 |
| `candidate` | 1/8 (+0/−1) | 7/8 (+2/−0) | 3/8 (+2/−0) | 11/24 | +12.5 [+0.0, +25.0] | 0.5000 | 0 | 84.49 / 34.49 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 2 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 2 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 2 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 12 distinct, checksummed four-game blocks. Archive SHA-256 is `4e9f7a8fd35fce162400e58dd33e62381686d6be3b998b71483bfeefc2b7c617`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
