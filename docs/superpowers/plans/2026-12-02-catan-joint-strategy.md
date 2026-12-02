# Joint Catan placement and strategy experiments

The prior wave found a small placement gain for the first-settlement recipe
score and a promising Knight/city continuation. Its fixed strategy selector
tied guard-matched raw. Test the placement rule, the strategy assigned at
setup, and state-dependent changes separately and together.

All comparisons use corrected standard rules, exact observed legal actions,
persistent opponents, and no domestic offers. Use the same immediate-win
guard for both focal continuations. Key dice by turn and steals by turn and
ordinal. Reshuffle the remaining development deck from an independent seed
at each branch root. Alternative policies start from the same actual state
when their interventions share a root. Their actions can change which
cards are drawn and which opponents get to act.

| Lane | Board IDs | Readout |
| --- | --- | --- |
| Opening routes and learned placement | 169190000–169190019 | Replay completed raw and recipe-first openings with guarded raw and Knight/city, over three chance streams. Train an opening router on paired outcomes and a placement picker on board-cross-fitted router outcomes. |
| Midgame pivots | 169191000–169191027 | Replay exact actionable own post-roll positions reached from both strategies. Train paired terminal-value differences from visible hand, board, production, and award race. Require a margin and cooldown for switching. |
| Placement confirmation | 169192000–169192011 | Cross first-settlement recipe and raw across both heuristic and mixed tables using the same boards. Keep the guarded raw continuation fixed. |
| Combined factorial | 169193000–169193015 | Run raw or recipe-first setup with guarded raw, a frozen opening-only router, or the same opening choice plus midgame pivots. Add fixed Knight/city and learned joint placement with each routing mode. |

## Combined factorial

Four focal seats per board and nine arms give 576 scheduled full games.
Even board IDs use three trading heuristics. Odd board IDs use a rotated
heuristic, finish, and expansion lineup. Controls play before loading
learned parameters. Model training never reads this panel. All arms use
the same one chance stream for each board and seat. Only the first setup
settlement can change. The second settlement and setup roads replan with
the current planner.

Measure the effect of opening selection on raw setup and the incremental
effect of pivots relative to that identical initial choice. Measure
recipe-first placement under each continuation, then compare their
differences to estimate interaction. Compare the learned placement
against recipe-first under the same routing rule. Report separate
lineup estimates, whole-board paired intervals, exact switches, and
verified decision traces. When no switch fires, the corresponding
opening-only and adaptive continuations must produce identical games.

Treat wins as primary and final VP and observed strategy changes as
diagnostics. The opening and midgame pilots use fixed candidate
continuations for their regression targets. Only the fresh games
measure repeated switching as an integrated policy.

## Fixed Knight/city start sensitivity

The pivot calibration proposed switches only from Knight/city to raw.
Before routed outcomes, schedule one more arm on the same 64 board-seat
assignments. Start it in Knight/city on raw placement and compare it with
the existing fixed Knight/city control. Keep the same pivot model and
chance stream. This isolates the calibrated direction even when the
opening router starts mostly raw.
