# How much future play separates two equally scoring roads?

We reconstructed **all 19** positions on which the previous site-directed policy changed a road. Each pair reproduced the original stock and alternate full-game action hashes. The 95% interval, resampling the 19 decision positions, was −1.32 to +21.05. These positions were selected because the earlier rule changed the edge, so this result applies to those disagreements. [Position-level outcomes](positions.jsonl.gz) · [Selection and scoring protocol](PROTOCOL.md)

For each position, we tried choosing the road using three of its new continuations, then tested that decision on the fourth. Each of the four took a turn as the withheld sample. Stock won ties in the *choice*. Copies of a position shared its actual hands and development deck, including cards a real player could not see. Each simulated seat still played from its own observation. This gives a diagnostic of how the choice transfers between future dice sequences for that position. [Scoring implementation](study.py)

| Measure used to choose the road in three other futures | Opening of next own turn | Opening of third later own turn | Opening of fifth later own turn |
| --- | ---: | ---: | ---: |
| Holding Longest Road | 28 wins | 28 wins | 29 wins |
| Building the nominated settlement | 28 | 28 | 29 |
| Focal visible points minus the strongest rival's visible points | 28 | 28 | 31 |

At the first checkpoint neither branch had ended. Award ownership and target acquisition were identical in **all 76 pairs**. The unresolved-only counts above exclude those already-decided branches. [Counts and comparisons at each horizon](summary.json)

The fifth-turn lead selected the site edge 16 times in the withheld comparisons, gained three wins and lost none. **Those gains came from only two physical positions**, 811300025 and 811303046. Its difference interval was 0.00 to +10.53 percentage points. Using the outright winner of the three training futures as the selector also won 31/76, with five gains and two losses. The earlier site-driven choice won more of these continuations than either selector. Its independent full-board test had already lost 25–26. A player that uses only actor-visible information needs its own fresh-board comparison. [Original full-board test](../../v8-tactical-decisions/roads/README.md)
