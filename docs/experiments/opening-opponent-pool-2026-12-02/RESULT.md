# Opening opponent pool qualification

The specialists passed the prespecified draft-diversity screen. Each pair
disagreed on at least 87% of held-out settlement menus and at least 45%
of held-out road menus. The setup audit and full-game panel used disjoint
boards. The smoke resolved all 24 games on its excluded board.

## Identical-menu audit

Numbers are exact target matches out of 576 menus per prompt. All audited
menus offered multiple actions. Each draft history contributed 192 menus
per prompt. Finish and expansion chose identical targets on every audited
menu. The heuristic matched both on 558 settlements and 565 roads across
the three histories.

| Specialist pair | Same settlement | Same road |
| --- | ---: | ---: |
| Ore–wheat–sheep and wood–brick | 11/576 (1.9%) | 291/576 (50.5%) |
| Ore–wheat–sheep and port | 60/576 (10.4%) | 316/576 (54.9%) |
| Wood–brick and port | 75/576 (13.0%) | 282/576 (49.0%) |

The port profile took a port vertex on 347/576 settlement menus. The
ore–wheat–sheep profile took 24 and wood–brick took 37. The original three
profiles took none on these menus. On mixed-table histories alone, the
three original profiles agreed on 183/192 settlement menus and 189/192
road menus. Each specialist pair disagreed on at least 87% of settlements
and 45% of roads on those same mixed-table menus. The audit estimates
choice agreement conditional on these encountered legal menus.
[Audit counts by history](audit-summary.json)

## Fixed focal planner by lineup

Each lineup played 32 games on the same eight boards and four seats.
Intervals are 95% whole-board bootstrap intervals. Deltas compare with
the original mixed lineup on the same assignments, in percentage points.

| Lineup | Raw wins | Raw win rate and interval | Paired delta and interval | Opponent wins |
| --- | ---: | ---: | ---: | --- |
| Mixed | 14/32 | 43.75% [31.25, 59.38] | Reference | Heuristic 6, finish 4, expansion 8 |
| Specialists | 9/32 | 28.13% [12.50, 43.75] | −15.63 [−31.25, 0.00] | Ore–wheat–sheep 9, wood–brick 8, port 6 |
| Hybrid | 8/32 | 25.00% [12.50, 37.50] | −18.75 [−40.63, −3.13] | Heuristic 10, ore–wheat–sheep 9, port 5 |

The hybrid is the better-supported competitive lineup on this panel.
The specialists lineup also exercises wood–brick drafts in full games,
and its paired interval reaches zero. Keep the mixed table for comparisons
with earlier work. The intervals are descriptive given eight boards.

## Full-game strength against the frozen mixed table

The focal policy alone changes between rows. These comparisons measure the
opening and its continuation together.

| Focal policy | Wins | Win rate and interval | Paired delta versus raw and interval |
| --- | ---: | ---: | ---: |
| Raw planner | 14/32 | 43.75% [31.25, 59.38] | Reference |
| Ore–wheat–sheep | 11/32 | 34.38% [21.88, 46.88] | −9.38 [−21.88, +3.13] |
| Port | 7/32 | 21.88% [6.25, 37.50] | −21.88 [−40.63, −9.38] |
| Wood–brick | 1/32 | 3.13% [0.00, 9.38] | −40.63 [−56.25, −25.00] |

Ore–wheat–sheep was the closest specialist to raw, with room for a
meaningful deficit in the interval. Port and especially wood–brick were
weaker as individual challengers on this reference table. Treat
wood–brick as a draft stress test. Its eight wins in the specialists table
show how lineup composition can change role results. All 192 games
resolved, and every comparison passed the common roll-prefix check.
[Full-game results](panel-summary.json)

## Scope

The games used zero domestic offers. Public maritime exchange was
available. They measure competition among these frozen policies under
that offer regime. They do not estimate rated human performance or
capture negotiation, targeted refusals, or adaptation across games.
The repository's Colonist log fixtures provide log-parsing coverage, with
no established strong-player calibration set used here.

The evaluation-only native value-function and depth-two alpha-beta
references remain tied to verified sources. The native installation
check stopped at a `players/value.py` hash mismatch on the corrected
engine pin, so the strength benchmark uses the frozen public mixed table
throughout. The benchmark used a clean archive of commit `643c42c9` plus
the study modules and protocol, excluding unrelated workspace edits.
[Protocol and reproduction](README.md)
