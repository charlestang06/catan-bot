# Placement, opening strategy, and midgame pivots

The recipe first settlement was the most promising placement change.
The models for choosing a setup strategy and switching midgame did not
establish a win gain in fresh play. The experiments completed 1,428
game runs across calibration, holdout, and a fixed-start sensitivity
check. Exact verification replays and smoke games are counted separately.

## Independent experiments

| Experiment | Result |
| --- | --- |
| [Crossed placement test](PLACEMENT.md) | First-pick recipe won 17/48 vs 15/48 against three heuristics and 16/48 vs 12/48 against the mixed table, on the same boards. Mean final VP also rose on both tables. Both paired win intervals include zero. |
| [Opening router and joint first pick](OPENING-ROUTER.md) | 372 full games supplied the paired setup and first-pick labels. Board cross-fit gave 30/120 wins for the router and the joint picker, versus 33 for guarded raw with raw placement. Which strategy won more streams reversed across placement candidates in four of 22 divergent cases. |
| [Paired midgame calibration](MIDGAME-PIVOTS.md) | 224 continuations from 56 roots. Out-of-board predictions chose 14 switch opportunities, all Knight/city to raw. A one-time change won 40/112 vs 38/112 for keeping the starting strategy. Fixed raw won 41/112. |
| [Pivot from fixed Knight/city starts](KNIGHT-START.md) | The live pivot used 39 switches and won 14/64 vs 18/64 for fixed Knight/city. There were four gains and eight losses, for −6.25 percentage points with a board interval of −17.19 to +4.69 points. All 25 no-switch games exactly reproduced their controls. |

## Fresh combined games

Each arm played four focal seats on each of 16 boards. Eight boards used
three trading heuristics, and eight used heuristic, finish, and expansion.
Lineup subgroups use different boards. The separate crossed placement
test isolates lineup differences with the same boards in both contexts.

The first policy choice was made from the completed public opening. The
adaptive arms started with the exact same choice and could pivot at the
first actionable own post-roll decision of a turn. Both strategies used
the same immediate-win guard. The pivot considered army pressure,
affordable builds and purchases, current production, and public access to
settlement sites. A switch had to clear both an eight-percentage-point edge
and a model uncertainty check. The controller required three own turns
between switches and a change in the evidence before reversing.

| First settlement | Guarded raw wins / 64 | Opening choice held fixed wins / 64 | Midgame pivots wins / 64 | Executed switches |
| --- | ---: | ---: | ---: | ---: |
| Raw | 17 | 17 | 15 | 21 |
| Recipe | 18 | 19 | 17 | 20 |
| Learned joint picker | | 17 | 15 | 22 |

Fixed Knight/city with raw placement won 18/64. Recipe plus opening-only
routing led this panel with 19 wins. Recipe gained two wins under the
opening router and one under guarded raw, for an interaction of +1.56
percentage points with a board interval of −3.13 to +6.25 points.
The interaction with adaptive routing was also +1.56 points with a
board interval of −6.25 to +9.38 points. The learned first-pick model
changed five openings, with identical win outcomes to raw placement
under opening-only routing. These comparisons leave the interaction uncertain.

All three adaptive arms lost two wins relative to their own opening-only
controls. Each gained one win on the three-heuristic subset and lost
three on the mixed subset. These arms share many openings, so the
three totals describe related comparisons. Of the 63 executed switches,
45 went from Knight/city to raw and 18 went from raw to Knight/city.

## Exact switch replays

- On board 169193000 in seat 3, the joint policy switched from raw
  to Knight/city on turn 77 at eight known VP. It ended the turn with its
  three ore. The static arm exchanged those cards for wood. The pivot
  won at 11 VP and the static arm lost at nine.
- On mixed board 169193003 in seat 2, the joint policy switched from
  Knight/city to raw on turn 24 with four wheat and one wood. It passed
  on a four-wheat-for-brick exchange the static arm made. The pivot lost
  at eight VP and the static arm won. Both replays recover the exact
  first action divergence and play the resulting trajectories to a winner.

Training labels estimate the value of a fixed continuation through the
end of the game. Live play can revisit the choice on later turns.
The training and live decision horizons differ, particularly when a
temporary change would secure one build or block a rival.

## Next parallel experiments

- **Placement.** Keep recipe-first as the hand-built reference. Sample
  multiple legal alternatives and more futures for each. Train the second
  settlement on menus reached after a changed first pick, and compare
  each stage with a fresh board split.
- **Strategy.** Label a pivot as committing to a different strategy for
  two or three own turns, then return both branches to the same
  controller. Target exact disagreements after a site closes, an army
  claim changes, or a roll makes a different build affordable. Capture
  states reached by policies that already pivot.
- **Combination.** Write the value of a placement against each
  continuation from paired rollouts. Combine a better placement method
  and a better pivot rule only after each clears its own fresh comparison.
  Keep fixed Knight/city and guarded raw in the combined panel.

## Reproduction

The [study plan](../../superpowers/plans/2026-12-02-catan-joint-strategy.md)
records the role schedule, staged controls, and fixed-start sensitivity.
The frozen [opening model](opening-router-frozen.json) and
[midgame model](midgame-router-frozen.json) can be loaded directly.
Run the combined comparison in the locked environment.

```sh
PYTHONPATH=src python -m tools.joint_strategy_study --phase controls --out NEW_DIR
PYTHONPATH=src python -m tools.joint_strategy_study --phase routed --out NEW_DIR \
  --opening-model docs/experiments/catan-joint-strategy-2026-12-02/opening-router-frozen.json \
  --pivot-model docs/experiments/catan-joint-strategy-2026-12-02/midgame-router-frozen.json
```

The local `runs/joint-strategy/` archive has the exact game packets,
paired summaries, source and model bindings, and validation receipts.
Verification rebuilt all 576 combined outcomes, checked 209,133 common
rolls across 2,304 pairs, and reproduced three switched games and their
static counterparts from the archived setup and model bytes.
