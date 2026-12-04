# Strength study — ladder-implementation-check

Smoke panels check that the runner and policies can finish games. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 2/8 | 4/8 | 3/8 | 9/24 | — | — | 0 | 64.57 / 23.41 |
| `candidate` | 3/8 (+1/−0) | 5/8 (+2/−1) | 5/8 (+2/−0) | 13/24 | +16.7 [+8.3, +25.0] | 0.1250 | 0 | 65.48 / 32.68 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 2 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 2 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 2 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 12 distinct, checksummed four-game blocks. Archive SHA-256 is `257f91656197c62a8e02d50cc0e355a6cba51811ff4600c3a603f36a464bc3ea`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
