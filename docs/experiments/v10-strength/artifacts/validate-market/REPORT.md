# Strength study — validate-market

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 13/48 | 23/48 | 11/48 | 47/144 | — | — | 0 | 67.69 / 24.69 |
| `adaptive` | 17/48 (+7/−3) | 25/48 (+8/−6) | 16/48 (+8/−3) | 58/144 | +7.6 [+0.0, +15.3] | 0.0896 | 0 | 68.81 / 41.49 |
| `combined` | 13/48 (+10/−10) | 25/48 (+8/−6) | 22/48 (+17/−6) | 60/144 | +9.0 [-1.4, +19.4] | 0.1433 | 0 | 95.33 / 49.65 |
| `frontier-army` | 17/48 (+10/−6) | 21/48 (+6/−8) | 14/48 (+10/−7) | 52/144 | +3.5 [-4.9, +11.8] | 0.5262 | 0 | 89.98 / 27.81 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 12 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 12 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 12 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 144 distinct, checksummed four-game blocks. Archive SHA-256 is `2c083934c169fe7317b3b0fa37e89029ff721dc8ed6e7e657100b26a30a51ff0`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
