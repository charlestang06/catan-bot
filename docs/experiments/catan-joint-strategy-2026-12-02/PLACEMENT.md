# First-settlement recipe on two tables

The preceding first-settlement ablation gained three wins against heuristics
on 12 separate boards, with a paired interval crossing zero. The new
confirmation froze the same first-only public recipe selector at `108dab64`
and tested it against raw placement on boards 169192000–169192011. All four
focal seats faced both three heuristics and a rotating table of one heuristic,
one fixed finish opponent, and one fixed expansion opponent.

The recipe arm selects the highest fixed recipe score from the same public
slate at the first focal settlement. The control uses the raw action.
Both use raw for setup roads and the second settlement and guarded raw for
the rest of the match. Games use standard corrected rules with domestic
offers disabled. Each board and seat has one chance key across both placements
and tables. The simulator uses a shared development deck shuffle, turn-keyed
dice, and robber steals keyed by turn and steal index. Identical first
picks require identical setup actions, continuation trace digests, rolls
and terminal outcomes. Shared rolls are checked across all four games for
each board and seat.

## Results

All 192 games resolved. Recipe gained two wins against three heuristics and
four against mixed opponents. The paired win and VP intervals crossed zero
in both tables.

| Opponents | Wins raw / recipe | Gains / losses | Win difference, 95% board interval | Final VP raw / recipe | VP difference, 95% board interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 15 / 48 · 17 / 48 | 6 / 4 | +4.17 pp [−8.33, +16.67] | 7.250 / 7.750 | +.500 [−.188, +1.250] |
| Heuristic, finish, expansion | 12 / 48 · 16 / 48 | 6 / 2 | +8.33 pp [−2.08, +18.75] | 7.083 / 7.479 | +.396 [−.104, +.917] |

The mixed-minus-heuristic difference in the placement effect was +4.17
percentage points for wins [−4.17, +12.50] and −.104 VP [−.667, +.396].
Intervals resample the same 12 boards. The exact first picks agreed across
lineups for every board and seat within each arm. Recipe chose a different
first site from raw in 27 seats per table. All 21 unchanged seat pairs per
table reproduced the same full action sequence and terminal result.

## Opening patterns

| Opponents | Early city raw / recipe | Early settlement raw / recipe | Mean roads raw / recipe | Final Longest Road raw / recipe | Final Largest Army raw / recipe |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three heuristics | 14 / 10 | 12 / 17 | 6.92 / 7.73 | 16 / 20 | 14 / 16 |
| Heuristic, finish, expansion | 10 / 9 | 14 / 15 | 5.98 / 6.96 | 11 / 16 | 14 / 15 |

Early counts report games reaching the first city or first post-setup
settlement within 32 table turns after setup. Road and award counts
describe the realized games under each placement.

- On board 169192000 in seat 0, the selector left vertex 8 with eleven wheat
  pips for vertex 1 with two wood, four wheat and three ore pips. Recipe won
  on both tables. Its first post-setup settlement came eight table turns
  sooner against three heuristics and four turns later against mixed
  opponents.
- On board 169192002 in seat 3, recipe chose vertex 5 over 23. It lost on
  both tables while raw won. Against three heuristics its first city came
  68 table turns later. On the mixed table both arms built their first city
  at turn 89 and recipe built a settlement 16 turns sooner. That earlier
  settlement still ended in a loss.

## Reproduction

The ignored `runs/joint-strategy/placement/` archive contains the source
bindings, 48 matched seat packets, exact setup menus and choices, keyed
rolls, trace digests and paired results. Verification checked every packet
digest, recovered all 192 exact first picks, and compared the 288 shared roll
prefixes across the four games on each seat. All 52 focused tests and Ruff
passed. Raw remains the default.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.joint_placement_study --workers 2 --out NEW_DIR
```
