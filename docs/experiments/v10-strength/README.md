# Qualifying a stronger V10

Pinned V9 is the reference for a stable V10. The first V10 prerelease won 16 of 48 confirmation games versus 22 for V9. Its release is labeled as a failed win-rate experiment. The qualification study requires an improvement of at least five percentage points on fresh boards, a positive lower 95% board-bootstrap bound, and a two-sided board-level sign-flip p-value at most 0.05. All games must finish, and both decision and offer latency must meet the limit. [Original pilot](../v10/README.md) · [Frozen protocol](PROTOCOL.md)

Each assignment pairs a board, physical seat and opponent lineup across policies. Each field uses all four seats on every board. The three equally weighted fields contain three pinned V9s, a lineup of mixed-strength bots, and a tournament-trained proxy alongside two pinned V9s. All matches use the 4,000-step production evaluator with the multi-offer market.

| Development stage | Focal games per arm | Result | Frozen implementation |
| --- | ---: | --- | --- |
| [Opening, production and prices](artifacts/screen-valid/REPORT.md) | 36 | Recipe opening with early production spending and trades won 18, versus 12 for V9. | [313cec7](https://github.com/charlestang06/colonist-rl/tree/313cec74355629511a13e671a75edf45299a7dde) |
| [Army, draft and sellers](artifacts/screen2/REPORT.md) | 36 | A city and Largest Army specialist won 15, versus 10 for V9. | [862031a](https://github.com/charlestang06/colonist-rl/tree/862031a96fb2866e9844941b1f7a739e739e9b3c) |
| [Independent validation](artifacts/validate/REPORT.md) | 120 | V9 won 42. The two early leaders won 40 and 41. The strongest combination won 43. | [862031a](https://github.com/charlestang06/colonist-rl/tree/862031a96fb2866e9844941b1f7a739e9b3c) |
| [Simulated drafts, roads and bargaining](artifacts/screen3/REPORT.md) | 60 | Adaptive bargaining won 31, versus 20 for V9. It gained 14 wins and lost three. Its median game-level p95 offer latency was 68 ms versus 14 ms. | [bf6d318](https://github.com/charlestang06/colonist-rl/tree/bf6d318e583dcf2b4ff9bf3c09faa970c3a206c8) |

The initial opening-and-spending screen stopped when the quote contract rejected NumPy integer card counts from an experimental seller. The repaired nine-arm manifest reused valid blocks at the same frozen source. The corrected seller was evaluated on separate second-screen boards. Each linked report includes uncertainty, all fields, unresolved-game counts, timings and original checksummed records.

## Sequential price ladder candidate

The alternative release candidate uses V9’s move policy with the sequential price ladder. Its offline audit compares every proposed price and ordered audience on 370 archived opportunities. Its 48 full-game records matched the original research outcomes on six development boards, and four ladder workers completed an official native game in 46 turns. The existing native and matched-game implementation receipts in this directory belong to the adaptive-market candidate at `51e690b`. [Price ladder implementation audit](ladder/README.md) · [Ladder native receipt](ladder/native/receipt.json) · [Adaptive-market native receipt](native/receipt.json)

## Reproduce a panel

Use the implementation linked for the stage. Start Python with the declared hash seed and one BLAS thread per process. The runner also binds the engine, packages, Python runtime, checkpoints and hash probe in each receipt. The existing runner can resume the simulation and reuse complete compatible blocks. [Runner documentation](../../v9-research.md)

To recompute the analysis from existing game records, extract that stage’s receipts into an empty directory. The following example uses the larger development validation.

```sh
study=docs/experiments/v10-strength
work=$(mktemp -d)
tar -xzf "$study/artifacts/validate/receipts.tar.gz" -C "$work"
PYTHONPATH=src .venv/bin/python "$study/analyze.py" "$work/records" "$work/cache"
```
