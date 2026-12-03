# The default agent reaches more of its intended settlement sites

**V7 bought the exact site named by its first setup road in 54 of 128 games. V6 bought that same site in 22.** The paired gain was 25.00 percentage points, with a descriptive 95% whole-board interval of 14.06 to 35.94. Each agent won 50 games. V7 is the default by maintainer direction for its destination planning. This panel leaves its win advantage unresolved. [Frozen protocol](protocol.md) · [Implementation and earlier experiments](DESIGN.md) · [Paired game journal](games.jsonl.gz)

## Full games

Sixteen fresh four-player boards were played in all four focal seats at two opponent tables, with matched boards, development decks and chance. The primary result counts every assignment. A win gained means that only v7 won that pair. The interval resamples all seats and both tables together by board for the pooled comparison and all four seats by board within a lineup.

| Opponents | Assignments | V6 wins | V7 wins | Gained / lost | Win difference in points (95% interval) | Mean capped VP, v6 → v7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Heuristic, ore–wheat–sheep specialist, port specialist | 64 | 34 | 32 | 7 / 9 | −3.13 (−14.06 to +7.81) | 8.594 → 8.438 |
| Three v5 planners | 64 | 16 | 18 | 6 / 4 | +3.13 (−4.69 to +10.94) | 7.125 → 7.297 |
| Combined | 128 | **50** | **50** | **13 / 13** | **0.00 (−5.47 to +5.47)** | **7.859 → 7.867** |

The first game-changing action on 101 assignments was a different road edge. On 19 it was a pass in place of a road, and on one it was a settlement in place of a road. Seven pairs produced the same complete action and offer trace. These are games against bots. [Terminal counts, lineup splits and uncertainty](summary.json)

## Opening goals and exact settlements

For each assignment we recorded v7’s active primary site immediately after the relevant setup road, then looked for a later **paid settlement at exactly that vertex** in each arm. There were 128 primary nominations at each placement. The two rows can name the same site. Return choices may already reflect differences between the two games. These comparisons measure the fate of v7’s actual nominations.

| Primary goal | V6 later settled the same site | V7 later settled it | Paired gain in percentage points (95% interval) | Games using a rate uniquely supplied by that site, v6 → v7 |
| --- | ---: | ---: | ---: | ---: |
| After first road | 22/128 | **54/128** | **+25.00 (+14.06 to +35.94)** | 7 → 34 |
| After return road | 47/128 | **59/128** | **+9.38 (+1.56 to +17.97)** | 6 → 15 |

The return road itself pointed toward the active primary site's connecting edge in 84 games. In the other 44, v7 kept a primary destination from its existing network while orienting the return road. Across those 84 direct nominations, the subsequent paid build occurred 36 times for v7 and 29 times for v6. The supplemental rescore includes all 128 active primaries in the second row above. [Rescore and uncertainty](check_journal.py) · [Opening counts](summary.json)

## What the agent actually built

- Across 128 games v7 placed **688 paid roads, 335 post-setup settlements and 238 city upgrades**, compared with **758, 321 and 222** for v6. The new agent built 26 of its 52 free roads and 343 of its 688 paid roads as the explicit next edge on a declared route. Other choices included award roads and actions produced by the existing tactical and funding policies.
- V7 reached **269 of 435** distinct sites nominated on roads, **61.84%** (whole-board 95% interval **56.98% to 66.35%**). A site contributes once per assignment. On **258 of its 335** post-setup settlement purchases it built at the target already active before the decision. It bought at least one road-nominated settlement in 126 of 128 games.
- The agent nominated **87 distinct sites** with at least two named remaining edges after setup. It built all the originally named edges in their specified order for **76**. It went on to build the exact settlement after those edges for **56**, spread over 49 games. On board 846105000 at the hybrid table, seat three declared site 7 with edges 33 and 7. It bought edge 33 on turn 32, then edge 7 and settlement 7 on turn 36. Turn numbers are simulator-wide and site IDs and edge IDs are separate namespaces.
- In 90 recorded decisions the agent kept wood and brick for an already connected site instead of paying for a road. On two more it declined a paid dead-end road. Records also captured 72 switches to a backup after a blocked primary. The outcome of an individual switch can depend on later rolls, trading and rival choices. [Full observations](games.jsonl.gz) · [Independent route rescore](check_journal.py)

## Verification

Every one of the 128 retained v6 action and offer traces matched a separate run from the unmodified v6 source at `4d94d3d3`. All 256 scored games terminated with matching engine winners and observed totals for all four seats. Every chosen action was an original legal menu object. All paired initial deck digests matched, and 18,592 recorded die totals matched the scheduled keys. Both lineups independently reproduced the full game record for the prespecified first-board seat in each arm. A second calculation regenerated the wins, reversals, capped scores and all three confidence intervals directly from the published journal. [Source hashes and engine receipt](sources.json) · [Reproduction instructions](REPRODUCE.md)
