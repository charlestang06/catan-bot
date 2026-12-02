# Second settlements, temporary pivots, and robber victims

The victim-only robber rule produced the clearest win signal. A fixed
recipe score led the standalone second-settlement test. The learned
second pick improved on recipe-first with the usual second pick in the
combined panel. The short pivot abstained from both raw-start arms.

The four studies scored 1,636 full-game runs and terminal
continuations across calibration and holdout. This counts actual games
when exact duplicate placement trajectories share a replay. Smoke
games and short mechanism replays are separate.

## Independent tests

| Lane | Result |
| --- | --- |
| [Second settlement from real recipe-first openings](PLACEMENT.md) | Raw second 25/96, fixed recipe second 33/96, learned second 31/96. Mean final VP was 7.14, 7.73, and 7.69. The recipe win difference was +8.33 percentage points with a 95% board interval of −1.04 to +18.75. The learned difference was +6.25 points with an interval of −2.08 to +14.58. |
| [Two-turn pivot](SHORT-PIVOTS.md) | Guarded raw and raw-start pivot both won 12/48 with exact trace identity. The pivot scored 119 true disagreements and entered zero times. A Knight/city start exercised 61 temporary switches with every restore on schedule. It won 11/48 versus 12/48 for fixed Knight/city, while mean VP rose from 7.00 to 7.29. |
| [Robber victim only](ROBBER-VICTIM.md) | Same tile, different victim: 18/48 versus 17/48 against three heuristics, and 16/48 versus 12/48 against mixed opponents. The mixed gain was +8.33 points with a 95% board interval of +2.08 to +14.58. The between-table difference remains uncertain. |

The placement fit played 320 games across actual second-settlement
menus. It weighted openings where recipe changed the first settlement.
On those openings in the live panel, fixed recipe won 24/70, learned
won 23/70, and raw won 17/70.

The short pivot calibration made both branches restore the same
guarded strategy before the third own turn. Out-of-board evaluation
gained three wins over keeping the existing strategy, on 84 paired
futures. All 15 recommended changes started in Knight/city. The live
Knight/city comparisons show the performance of actual temporary
switches. The raw comparisons measure the behavior of the abstention
gate on that population.

The robber rule is a reconstruction from the side-chat findings. It
kept the tile fixed in all 92 overrides and used public threat,
estimated resources, and point-build costs to pick a victim. The
15 changed-root replays supplied 30 paired short futures. The choice
newly funded six city or settlement builds versus zero for raw.
Focal scoring after the steal rose from 13 to 21 paired futures.
The leader-scoring count was seven under each choice. On mixed
board 169196002 in seat 1, raw stole ore and the victim rule stole wheat
on the same tile. The leader scored only under raw in both mechanism
streams, and the victim arm also won the full-game pair.

## Combined crossed panel

The factorial held the recipe first settlement fixed across both
second-pick and pivot options. It used the same 12 boards and all four
focal seats on both lineups. This preserves whole-board pairing for
pooled estimates. The unchanged full opening and fixed Knight/city
supply additional controls.

| Policy | Wins against H / 48 | Wins against mixed / 48 | Total / 96 | Mean final VP |
| --- | ---: | ---: | ---: | ---: |
| Raw opening, guarded raw | 15 | 12 | 27 | 7.125 |
| Recipe first, guarded raw | 15 | 9 | 24 | 7.198 |
| Recipe first, fixed Knight/city | 17 | 10 | 27 | 7.500 |
| Recipe first and learned second, guarded raw | 15 | 11 | 26 | 7.323 |
| Recipe first, two-turn policy on guarded raw | 15 | 9 | 24 | 7.198 |
| Recipe first and learned second, two-turn policy | 15 | 11 | 26 | 7.323 |

The learned second placement changed 55 of 96 menus. It gained ten
wins and lost eight relative to recipe-first with the raw second pick.
The net +2.08 percentage point estimate has a 95% board interval of
−4.17 to +9.38 points. On heuristic board 169197000 in seat 1, changing
the second settlement from vertex 1 to 2 turned a four-point loss
into a win. In seat 3 on the same board, changing vertex 22 to 12 turned
a win into a four-point loss. Both exact placement and endpoint pairs
were reproduced.

The adaptive policies scored 234 qualified opportunities with the raw
second settlement and 267 with the learned second settlement.
Both chose zero interventions and exactly matched their corresponding
controls. The measured interaction is zero on these boards.
The effect of a switch executed from these combined openings remains
unmeasured.

Verification checked all 576 games, 279,126 shared rolls over 3,168
paired prefixes, and 408 complete same-setup, no-pivot trace identities.
It rebuilt the whole-board summaries and checked both frozen model
files and both inference sources.

## Next experiments

**Robber.** Repeat the exact victim-only rule on a larger crossed panel.
Make the mixed-table win difference primary and track heuristic-table
portability, exact victim changes, and builds enabled by the steal. If it
replicates, compare the best legal tile-and-victim pairs separately.

**Destination-aware roads.** Choose a specific settlement or port before
choosing an edge. Use the public graph in `road_continuation.py` for legal
destinations one to three roads away. Include road and settlement stock,
rival blocking, the full route cost, bank options, and whether the site
adds a missing resource or makes an existing surplus useful. Estimate
when the route can be funded and how soon a rival can claim the site.
Use the public turn planner's `PositionEvaluator` to compare advancing
the route with passing, trading, or building elsewhere. Keep the same
immediate-win guard and setup in three matched arms: current planner,
destination recalculated each decision, and destination carried across
turns until blocked or materially worse. Measure whether a paid road
reaches its intended site, whether the site resolves the expected
bottleneck, and why targets were abandoned. Test initial road direction
in a separate ablation.

## Reproduction

The [protocol](../../superpowers/plans/2026-12-02-catan-short-pivot-wave.md)
lists the seed roles and guardrails. The [placement model](second-placement-frozen.json)
and [pivot model](short-pivot-frozen.json) are tracked. Run the crossed
experiment in the locked Python environment.

```sh
PYTHONPATH=src python -m tools.short_pivot_factorial --phase controls --out NEW_DIR
PYTHONPATH=src python -m tools.short_pivot_factorial --phase routed --out NEW_DIR \
  --placement-model docs/experiments/catan-short-pivot-wave-2026-12-02/second-placement-frozen.json \
  --pivot-model docs/experiments/catan-short-pivot-wave-2026-12-02/short-pivot-frozen.json
```

The local `runs/short-pivot-wave/` directory contains game packets,
source and model bindings, exact comparisons, and the evidence manifest.
