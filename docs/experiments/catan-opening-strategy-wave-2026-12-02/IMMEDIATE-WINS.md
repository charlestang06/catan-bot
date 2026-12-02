# Immediate Catan wins and proof search

The raw planner won **19 of 64** games, the immediate-win guard won
**20 of 64**, and the guard with full search and carry won **21 of 64**.
Each added layer gained one focal win and lost zero on this panel. All
three paired 95% intervals include zero.

| Arm | Focal wins | Missed legal immediate wins | Overall p95 | Near-ten post-roll p95 |
|---|---:|---:|---:|---:|
| Raw planner | 19/64 | 13/29 | 9.77 ms | 20.18 ms |
| Immediate guard, then raw | 20/64 | 0/17 | 9.69 ms | 18.90 ms |
| Same guard, then full proof search and carry | 21/64 | 0/18 | 10.30 ms | 27.20 ms |

All three arms independently completed four focal seats on each of 16
fresh boards, seeds 169150000–169150015. Each matched game used the corrected
standard engine, three persistent heuristic opponents, the same board and
action seeds, and no domestic offers. The fresh seed range had no exact
matches in the prior plain-text run artifacts and source checked.

Both treatments use the same public guard before the underlying planner.
It can pick an exact menu action at seven to nine known victory points on
a standard actor turn. It checks paid builds, road awards with incumbent
ties, and known Knight wins before or after the roll. The full arm then
runs the existing bounded post-roll search and carry on the raw planner
when the guard has no win. The near-ten timing column uses focal post-roll
decisions at seven or more known points in the normal turn phase. It
contains 573 raw, 541 guard, and 519 full-arm samples from actual gameplay
and excludes post-decision audits. The two-worker panel took 186 seconds.

## Paired results

| Contrast | Focal gains / losses | Win-rate difference | 95% board interval | Exact changes / turns | Same-turn wins on changed turns |
|---|---:|---:|---:|---:|---:|
| Guard vs. raw | 1 / 0 | +1.56 pp | 0.00 to +4.69 pp | 10 / 10 | 10 vs. 5 |
| Full vs. guard | 1 / 0 | +1.56 pp | 0.00 to +4.69 pp | 11 / 7 | 7 vs. 3 |
| Full vs. raw | 2 / 0 | +3.13 pp | 0.00 to +7.81 pp | 22 / 13 | 13 vs. 6 |

Intervals use 10,000 whole-board bootstrap resamples. Changed actions
compare exact menu choices on the treated observation. The corresponding
control replay starts at the first changed decision on each turn and runs
through turn end. The first actual divergence in each independently played
pair matched the audit. The corrected engine certified all 24 chosen
multi-action proof instances, including carried suffixes. Two of the raw
arm's 13 immediate misses were pre-roll Knight wins. The immediate-win
denominators reflect each arm's own decision trajectory.

- On board 169150007 in seat 1, the guard selected road 1 for an immediate
  Longest Road win where raw built settlement 44. Full search also won
  this game, four turns earlier.
- On board 169150008 in seat 1, full search proved roads 19 and 5 for a
  same-turn Longest Road win. The guard and raw both started with road 58
  and lost to seat 0 three turns later.

## Historical replays and latency

The immediate guard reproduced the road 14 win over road 48 on board
169110024 in seat 2. On board 169110030 in seat 1, only the full proof
arms finished the known sequence of city 2, four wheat for brick, and
road 6 for Longest Road. At all three prior pre-roll Knight positions,
169110005 in seat 1, 169110026 in seat 1, and 169110030 in seat 0, the
guard and full arm played the winning Knight directly. Raw and the prior
post-roll wrapper rolled first. These five replays are outside the fresh
panel.

The previous 2.71-second wall-clock maximum was board 169110014, seat 3,
version 247, at zero-based focal decision 73. Deterministic single-process
replay reconstructed the original wrapper with no pending route. Its
search exhausted 132 transitions and delegated to raw, which traded
four ore for one sheep. The 15 repeats had a median wall time of 29.44 ms,
a maximum wall time of 62.73 ms, and a maximum process CPU time of 32.46 ms.
The previous maximum did not reproduce. A separate instrumented call spent
about 56 ms cumulatively in the raw planner and 21 ms in proof search.
The replay establishes the work done at this state. The original
wall-clock delay has no confirmed cause.

## Reproduction

```sh
PYTHONPATH=src python -m tools.immediate_win_ablation \
  --out runs/opening-strategy-wave/proof --workers 2
PYTHONPATH=src python -m tools.immediate_win_regressions \
  --prior runs/follow-up-wave/proof \
  --out runs/opening-strategy-wave/proof/historical --repeats 15
```

The run directory contains a source and seed manifest, all 16 board
journals, the paired summary, exact historical observations, a latency
profile, and an independent checksum and verification record.

Verification recomputed the results for all 192 games from the board journals. The
focused planner, proof, topology, and evaluation suite passed 159 tests
and 13 subtests. Ruff lint and format checks passed.
