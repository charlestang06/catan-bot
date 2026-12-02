# Learning the second settlement after a recipe-first opening

Fixed recipe led the fresh comparison with **33/96 wins**, followed by
the learned second settlement at **31/96** and raw at **25/96**.
Both alternatives raised mean final VP by about half a point. The
paired win intervals span zero.

## Design

All arms play the fixed recipe rule at the first settlement. Both
focal setup roads use the raw planner, and every continuation uses guarded
raw after setup. The raw first settlement from the same live menu
provides the reference for whether recipe changed that action.

Calibration boards `169194000`–`169194019` contribute two rotating
focal seats each. The even boards use three persistent heuristic
opponents. The odd boards use a persistent heuristic and the fixed
finish and expansion portfolios. Each seat is focal five times with
each lineup. The corrected simulator uses the standard 10-VP rules,
legal maritime trades and zero domestic offers.

The actual second-settlement menu supplies four distinct nominees
using the existing opening slate. They include the raw action and
the highest fixed recipe score, with production and settlement access
supplying alternatives. Each nominee is played as an original legal
action on an identical second-settlement menu. The other players and
the focal player's final setup road proceed on the resulting legal
menus. Each completed opening is copied and played to a winner on
two shared chance streams. The streams couple rolls by turn, the
development deck order and robber theft randomness.

The terminal label is `won + 0.005 × final VP`. The two streams are
averaged for each nominee, then features and labels are centered
within each menu. The fitted ridge uses nine public features, an L2
penalty of 1 on standardized coefficients, and twice the fit weight
for menus following a changed first settlement. Inputs include
the fixed recipe score, resource coverage, production concentration
on one roll, port and frontier value, and modeled eight-roll affordability of roads,
settlements, development cards and cities. The learned challenger
needs a score edge above 0.015 to displace the raw settlement.
Calibration diagnostics hold out an entire board at a time.

The frozen model was saved before the first holdout games.
Holdout boards `169194100`–`169194111` use all four focal seats, with
the same lineup schedule and two common streams. The three arms keep
the raw second action, take the highest fixed recipe score, or use the
learned ranker. When two arms choose the same second settlement on
the same case, they share exactly the same replays.

## Calibration results

The 40 second-settlement menus supplied 160 nominees and **320
completed games**. Recipe changed the first settlement in 30 cases.
For cross-fitting, each policy has two scored streams per menu.

| Second settlement | Wins / 80 | Mean final VP | Wins after changed first / 60 | Second changes from raw |
| --- | ---: | ---: | ---: | ---: |
| Raw | 12 | 6.54 | 7 | 0 |
| Fixed recipe | 16 | 7.08 | 8 | 28 |
| Learned | 17 | 7.13 | 10 | 20 |

The learned ranker gained five wins over raw (+6.25 percentage
points, 95% board bootstrap −3.75 to +16.25) and one over fixed
recipe (+1.25 points, interval −3.75 to +6.25). It selected a
nominee outside raw and fixed recipe in five cases. These estimates
come from board-out-of-fold choices on the calibration panel.

## Fresh results

The 48 menus produced 96 matched outcomes per arm in **188 actual
games**. Recipe changed the first settlement in 35 cases.

| Second settlement | Wins / 96 | Mean final VP | Wins after changed first / 70 | Heuristics wins / 48 | Mixed wins / 48 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Raw | 25 | 7.14 | 17 | 15 | 10 |
| Fixed recipe | 33 | 7.73 | 24 | 16 | 17 |
| Learned | 31 | 7.69 | 23 | 15 | 16 |

| Paired comparison | Win-rate difference | 95% board interval | Mean VP difference | 95% board interval |
| --- | ---: | ---: | ---: | ---: |
| Fixed recipe minus raw | +8.33 pp | −1.04 to +18.75 pp | +0.59 | +0.10 to +1.13 |
| Learned minus raw | +6.25 pp | −2.08 to +14.58 pp | +0.55 | +0.11 to +1.00 |
| Learned minus fixed recipe | −2.08 pp | −9.38 to +5.21 pp | −0.04 | −0.35 to +0.29 |

The learned policy changed 29 of the 48 raw second settlements,
including 21 after a changed first settlement. Nine choices used a
site outside both fixed controls. Relative to raw, learned gained
16 wins and lost 10 across the matched streams. Every net win gain
was on the mixed-table boards. The two lineup groups contain
different boards.

On board `169194101`, seat 2, recipe first moved the first settlement
from vertex 10 to 0. Learned second chose vertex 21 and fixed recipe
chose 39. Both won the two matched games, while raw second at vertex
15 finished with eight and six VP. Learned built its first city on
turns 12 and 44, compared with 64 and 76 for fixed recipe. On
`169194103`, seat 3, the learned choice kept the raw second settlement
at vertex 0. Fixed recipe chose 18 and won both streams, while learned
finished with nine and six VP.

## Verification

All 88 scored menus matched their original legal actions and setup
prefixes. The two panel audits checked 46,638 roll slots across 508
completed games. The unmodified calibration model was present before
holdout began. An independent weighted least-squares fit reproduced
its coefficients within `1e-12`, and an independent choice and label
readout recovered all reported wins. Repeating the three branches on
`169194101`, seat 2, reproduced the six-game journal byte for byte.
Twenty-one focused tests passed, along with Ruff lint and format
checks.

## Reproduce

```sh
PYTHONPATH=src python -m tools.second_placement_study \
  --phase calibration --workers 2 --out runs/short-pivot-wave/placement/calibration
PYTHONPATH=src python -m tools.second_placement_study \
  --phase holdout --workers 2 --out runs/short-pivot-wave/placement/holdout \
  --model runs/short-pivot-wave/placement/calibration/frozen.json
```

Load [the frozen model](second-placement-frozen.json) with
`SecondPlacementModel.load(path)` and call `choose(view, incumbent)`.
The archive records the source and model hashes, legal second menus,
setup and public checkpoint journals, per-stream endpoints and
rolls, and paired summaries.
