# Turn-win proofs on the raw Catan planner

The raw public planner won **33 of 128** games. The same planner with the existing
turn-win search and follow-through won **35 of 128**. Two matched games switched
from a loss to a win, and zero switched from a win to a loss. The paired difference
was **+1.56 percentage points**, with a **95% board bootstrap interval of
0.00 to +3.91 percentage points** from 10,000 whole-board resamples.

| Arm | Focal wins | All decisions p95 | Near-ten post-roll p95 |
|---|---:|---:|---:|
| Raw planner | 33/128 | 14.00 ms | 23.80 ms |
| Raw planner with turn-win proofs | 35/128 | 14.65 ms | 40.57 ms |

The two arms independently completed all four focal seats on each of 32 fresh
boards, seeds 169110000–169110031. Each game used standard rules, the corrected
Catanatron road topology, three persistent heuristic opponents, and no domestic
offers. Each pair matched board and action seeds. A near-ten sample is a focal
post-roll decision at seven or more known victory points in the normal turn
phase. The p95 is computed from 1,090 near-ten decisions in the raw arm and
1,023 in the proof arm. Timing includes each policy's own computation and
excludes the study's engine replays. The panel ran with two workers in 305 seconds.

## Exact decisions and conversions

On treatment observations, the proof layer changed 27 exact legal actions
relative to what the raw planner would select on the same menu. The changes
occurred on 17 turns in 17 games across 13 boards. The proof arm won all
17 changed turns. The raw arm won 11 of them when replayed from the same position.
Every first disagreement matched the independently played raw game's action and
the two arms' complete preceding action sequences. Four same-turn conversions
sped up a win that the raw arm also achieved later.

The corrected engine certified all 27 selected multi-action proof instances,
including carried suffixes, by executing each step from the current legal menu
and observing a focal win at the end of the same turn. Seventeen decisions used
a search proof, 10 used a carried proof, and nine searches exhausted the fixed
transition budget. The immediate-win audit found 40 decisions with a legal
one-action win in the raw arm, of which raw passed up 10. On its own trajectory,
the proof arm passed up three of 37. All three were pre-roll opportunities to
win by playing a Knight, outside the post-roll proof layer.

- **Board 169110024, seat 2.** At eight points, the proof layer built road 14
  for an immediate Longest Road win. Raw built road 48 and ended the turn.
  Opponent seat 0 won the raw game six turns later.
- **Board 169110030, seat 1.** Both arms started by building city 2 at seven
  points. A carried proof then exchanged four wheat for brick and built road 6
  for Longest Road. Raw ended the turn after the city and lost to seat 0 seven
  turns later.

## Reproduction

The [study runner](../../../tools/incumbent_turn_proof_study.py) uses the
same match driver as the earlier proof study. A separate board-7 smoke replay
matched the standard evaluator on the outcome, final points, step count, and
trade counts for all eight games.

```sh
PYTHONPATH=src python -m tools.incumbent_turn_proof_study \
  --out runs/follow-up-wave/proof --workers 2
```

The run directory contains the frozen seed and source manifest, 32 board
journals, the summary, and an evidence checksum index. The historical Race-22
and Race-31 replays both reproduced the combined layer's same-turn win under
the original race-teacher protocol. They are regression checks outside the
fresh panel. The 32 fresh seeds had no matches in the prior run manifests,
source, or compressed JSON and text artifacts checked.

The focused planner, proof, topology, and evaluation tests passed 156 tests
and 13 subtests. Ruff lint and format checks passed.
