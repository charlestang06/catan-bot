# First-settlement recipe ablation

The earlier placement TRAIN diagnostic favored the fixed public recipe
score on first settlements. Over 48 single-action rollouts per stage,
the recipe and raw choices won 20 and 15 from the first settlement,
and 14 and 15 from the second. The stages were sampled on raw setup
prefixes. The study runner and exact TRAIN diagnostic hash were frozen
at `88a1b057`, before the fresh comparison.

The ablation compared raw, recipe at the first settlement only, and
recipe at both settlements. The recipe arms selected the highest fixed
score on the existing four-candidate public slate. Raw chose setup roads
and every later action in all arms, using each game's realized board.
The two recipe arms shared both exact settlement menus, and the runner
checked that excluded stages returned the original raw action.

Each arm played all four seats on boards 169180200–169180211 against three
heuristics on the corrected standard simulator, with domestic offers
disabled. Each board and focal seat used the same initial seed and
opponent roles in all three arms. The excluded seed-7 smoke resolved all
three games and exercised a changed first pick with an unchanged second
pick.

## Results

All 144 games resolved. First-only won the most games and both-settlement
recipe finished with the highest mean VP. All paired win-rate intervals
crossed zero.

| Arm | Wins / 48 | Mean final VP | Changed first / second picks |
| --- | ---: | ---: | ---: |
| Raw | 18 | 7.458 | 0 / 0 |
| First-only recipe | 21 | 7.521 | 27 / 0 |
| Both-settlement recipe | 20 | 7.917 | 27 / 32 |

| Paired contrast | Wins gained / lost | Win-rate difference, 95% board interval | VP difference, 95% board interval |
| --- | ---: | ---: | ---: |
| First-only recipe minus raw | 7 / 4 | +6.25 pp [−6.25, +18.75] | +.063 [−.646, +.813] |
| Both-settlement recipe minus raw | 9 / 7 | +4.17 pp [−10.42, +18.75] | +.458 [+.021, +.875] |
| Both-settlement recipe minus first-only | 4 / 5 | −2.08 pp [−14.58, +8.33] | +.396 [−.208, +1.000] |

The incremental second-settlement test started at identical legal menus in
the two recipe arms. It changed nine final focal win outcomes across five
boards, with one fewer net win and a positive mean VP estimate. These
intervals resample the 12 shared boards. The panel estimates effects
against the three-heuristic table. Raw remains the default.

## Reproduction

The ignored `runs/opening-strategy-wave/first-pick/` archive contains the
TRAIN diagnostic copy, source bindings, 48 matched triplets, exact visible
settlement menus and picks, and the result summary. Verification recovered
all 288 exact selections, checked the packet and source digests, and
recomputed the paired results. The focused planner and simulator suite
passed 83 tests, and Ruff passed.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.opening_first_pick_study --workers 2 --train-diagnostics runs/opening-strategy-wave/first-pick/train-diagnostics.json --out NEW_DIR
```
