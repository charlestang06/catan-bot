# Strength study — repeat-offers

Development panels were used to select policies for further experiments. The reference is `v9-discard-value`. Every board was played once from each of four focal seats in the production multi-offer market, with a 4,000-step cap.

| Arm | Strong | Mixed | Human-style | All wins | Paired Δ, pp [95% CI] | Sign-flip p | Unresolved | Decision / quote p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `reference` | 7/24 | 13/24 | 4/24 | 24/72 | — | — | 0 | 81.08 / 31.01 |
| `fast` | 9/24 (+5/−3) | 14/24 (+4/−3) | 6/24 (+3/−1) | 29/72 | +6.9 [-4.2, +19.4] | 0.3916 | 0 | 77.28 / 33.32 |
| `ladder` | 5/24 (+3/−5) | 18/24 (+6/−1) | 11/24 (+10/−3) | 34/72 | +13.9 [+0.0, +29.2] | 0.1597 | 0 | 71.88 / 34.91 |
| `rebid` | 9/24 (+6/−4) | 15/24 (+5/−3) | 8/24 (+6/−2) | 32/72 | +11.1 [-2.8, +23.6] | 0.1890 | 0 | 86.96 / 36.19 |

Each field cell gives focal wins over assignments. Parentheses give paired wins gained and lost against V9 on identical boards and seats. For an incomplete arm, the denominator counts all assignments and the unresolved column gives the missing outcomes. The pooled interval resamples complete four-seat boards within each field. The two-sided sign-flip p uses board-level win differences. The interval and p are descriptive for exploratory selection. Latencies are medians of each game’s focal 95th-percentile measurements. [Detailed per-field statistics](summary.json)

- **Strong** used 6 boards against `v9-discard-value`, `v9-discard-value`, `v9-discard-value`.
- **Mixed** used 6 boards against `v9-discard-heuristic`, `heuristic`, `greedy_no_trade`.
- **Human-style** used 6 boards against `human-tournament-v2`, `v9-discard-value`, `v9-discard-value`.

The archive contains six original field receipts and 72 distinct, checksummed four-game blocks. Archive SHA-256 is `265fa0ead1c1b6b581c22387a78937299c77737cd623f9d527d153415dfc3c39`. [Original runner data](receipts.tar.gz)

To reproduce the statistical summary from the project root, extract the archive into an empty directory and run the following with the project Python environment.

```sh
PYTHONPATH=src .venv/bin/python docs/experiments/v10-strength/analyze.py EXTRACTED/records EXTRACTED/cache
```
