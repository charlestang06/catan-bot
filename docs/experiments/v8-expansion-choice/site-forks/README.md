# One settlement choice under eight different futures

**On board 996821019, placing at vertex 26 left vertex 24 open and connected. Placing at 25 closed it.** When we replayed the choice under eight new futures, v8 bought 24 within two more own turns three times after choosing 26. It won four of the eight futures after choosing 26 and zero after choosing 25. This board was the only one of the eight splits where either original placement kept a distinct third connected vertex available for a subsequent purchase. [Game journal](futures.jsonl.gz) · [Original full-game screen](../ARENA.md)

We enrolled every first settlement disagreement from the completed 128-board screen. At each position, the released v8 planner selected every subsequent move for both branches. Across the 64 pairs, the alternative placement won **24 games** and the stock placement won **12**, with 15 wins gained and three lost. These eight positions were selected after the original full-game experiment. Seven came from the mixed specialist field, and each set of eight futures held the same original board, focal hand and private opponent hands fixed. [Pre-continuation protocol](PROTOCOL.md) · [Per-root results](summary.json)

| Board | Sites, stock → alternative | Stock wins / 8 | Alternative wins / 8 | Gained / lost | Conditional win-rate difference in points (95% interval) | Bought another connected site within two own turns, stock → alternative |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| 996821007 | 13 → 12 | 2 | 4 | 2 / 0 | +25.0 (−40.0 to +69.4) | 0 → 0 |
| 996821011 | 35 → 6 | 4 | 3 | 1 / 2 | −12.5 (−69.3 to +55.3) | 6 → 6 |
| 996821019 | 25 → 26 | 0 | 4 | 4 / 0 | +50.0 (−29.3 to +87.1) | 0 → 3 |
| 996821032 | 47 → 43 | 0 | 0 | 0 / 0 | 0.0 (−42.2 to +42.2) | 0 → 0 |
| 996821053 | 39 → 2 | 1 | 2 | 2 / 1 | +12.5 (−55.3 to +69.3) | 6 → 7 |
| 996821061 | 48 → 46 | 1 | 2 | 1 / 0 | +12.5 (−42.0 to +57.5) | 0 → 0 |
| 996821101 | 52 → 15 | 4 | 8 | 4 / 0 | +50.0 (−29.3 to +87.1) | 0 → 6 |
| 996821127 | 36 → 37 | 0 | 1 | 1 / 0 | +12.5 (−42.0 to +57.5) | 0 → 0 |

Each root has eight paired draws. For the root's win probability difference, use the gain probability minus the loss probability. The conservative interval subtracts the upper bound for losses from the lower bound for gains, and the lower bound for losses from the upper bound for gains. Each input bound comes from a two-sided Clopper–Pearson interval with 97.5% coverage for its count in eight trials. The two intervals jointly cover a given root's input probabilities at least 95% of the time under independent draws. The intervals cover each root separately. The 64 pairs share eight positions.

Another connected site was settled soon enough in 22 alternative futures and 12 stock futures. The follow-up was often the other candidate vertex. On board 996821101 both sites remained available after the other placement. Starting at 15 produced both sites within two own turns in six futures. Starting at 52 produced both in zero. On board 996821011 each ordering yielded both sites six times, and the alternative lost one net game. Four other roots had no second open connected site immediately after either choice. New roads could still create other destinations later.

## Verification

The study regenerated both parent games on every enrolled board and checked their full game records against the published journal. It then reproduced the shared prefix, captured the native state after the stock controller selected its action, and cloned the driver, planner and opponents. Each branch submitted one original legal settlement. The player retained its copied stock planning memory and could revise its plan after observing the actual placement. Remaining deck and all common rolls matched inside each pair, steals used common turn/index seeds, and all 128 games finished with four-seat native score agreement. [Study script](study.py) · [Protocol and seed formula](PROTOCOL.md)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
.venv/bin/python docs/experiments/v8-expansion-choice/site-forks/study.py score
.venv/bin/python docs/experiments/v8-expansion-choice/site-forks/study.py run --workers 3
```
