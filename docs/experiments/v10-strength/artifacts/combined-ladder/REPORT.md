# Strength study — combined-ladder

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 5/24 | 15/24 | 12/24 | 32/72 | — | — | 0 | 50.77 / 15.78 |
| `combo` | 8/24 (+4/−1) | 18/24 (+4/−1) | 11/24 (+2/−3) | 37/72 | +6.9 [-2.8, +15.3] | 0.3071 | 0 | 53.23 / 24.44 |
| `ladder` | 9/24 (+5/−1) | 16/24 (+4/−3) | 10/24 (+2/−4) | 35/72 | +4.2 [-9.7, +16.7] | 0.7070 | 0 | 54.28 / 24.16 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 6 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 6 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 6 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 54 distinct, checksummed four-game blocks. Archive SHA-256 is `00ef3654ebf2a2d26794edbf4081fd8ea1423afa12307c0bb0c299bc627b225e`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
