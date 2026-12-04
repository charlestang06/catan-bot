# Strength study — confirm-strength

The confirmation role and its full assignments are recorded in the frozen manifests. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 63/256 | 117/256 | 74/256 | 254/768 | — | — | 0 | 75.94 / 27.11 |
| `candidate` | 73/256 (+42/−32) | 153/256 (+54/−18) | 109/256 (+62/−27) | 335/768 | +10.5 [+6.8, +14.2] | 0.0000 | 0 | 83.24 / 37.75 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The frozen confirmation rule uses this interval and p-value. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 64 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 64 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 64 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 384 distinct, checksummed four-game blocks. Archive SHA-256 is `ce587492e816161e944b22b6258ac6919d8585994ad40fc935631c797a0151f0`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
