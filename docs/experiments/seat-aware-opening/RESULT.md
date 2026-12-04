# Seat-aware opening placement

**Keep the recipe opener.** Forecasting which sites would survive until the return pick improved held-out predictions. It changed one first settlement in the gameplay pilot, with no earlier builds or additional wins.

Only the first settlement varied. The challenger valued the best surviving pair and its chance of funding a road, card or city within eight shared rolls. Both arms used the recipe for the second settlement and the same roads and continuation. The earlier draft heuristic also changed roads and tied 23/64 on confirmation. [Earlier trial](../opening-draft-search-2026-11-06/RESULT.md)

Each prediction combined 256 quality-weighted and 256 uniform legal snake drafts. The opponent model scored production, coverage and build recipes, accounting for the opponent’s first site on the return. Seats one to four face six, four, two and zero intervening picks.

## Held-out draft calibration

Development used 24 boards, four focal seats, and four forced first
settlements per board and seat (384 drafts). The fit put all weight on the
quality-weighted rollouts for seats one through three. Seat four requires
no fit because both rollout distributions give the same legal menu.

The held-out panel used eight boards and 128 forced drafts. Each label is
whether a site that was legal immediately after the forced first pick was
still legal when the focal player returned. Forced choices on the same
board are correlated, so the site counts describe coverage.

| Seat | Intervening picks | Sites | Observed survival | Forecast mean | Forecast Brier | Uniform legal Brier | Recipe availability Brier |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 6 | 1,601 | 60.15% | 59.26% | 0.1021 | 0.2200 | 0.3985 |
| 2 | 4 | 1,476 | 71.41% | 70.55% | 0.0968 | 0.1873 | 0.2859 |
| 3 | 2 | 1,357 | 84.45% | 84.17% | 0.0762 | 0.1258 | 0.1555 |
| 4 | 0 | 1,251 | 100.00% | 100.00% | 0.0000 | 0.0000 | 0.0000 |

Uniform legal rollouts estimate overall survival almost as closely for the
first three seats. The quality-weighted forecast improves on them by
distinguishing crowded high-value locations from less contested sites.
Restricting to the incumbent recipe's actual first choices also lowers Brier
error in seats one through three (0.1011, 0.1050, 0.0841 versus 0.2221,
0.1894, 0.1246). The archived calibration includes reliability bins for both
sets of drafts. [Calibration data](calibration.json)

## Paired gameplay pilot

The excluded smoke resolved all eight games on board 198722999 with
identical arms in all four seats. The fresh pilot resolved all 64 games
on boards 198723100–198723107, for 32 matched pairs covering every focal
seat on every board.

| Metric | Recipe | Forecast |
| --- | ---: | ---: |
| Full-game wins | 10/32 | 10/32 |
| Mean rolls to first build or development purchase | 6.375 | 6.500 |
| Median rolls to first build or development purchase | 4.0 | 4.5 |
| First-settlement scoring latency, median / p95 | 57.6 / 115.2 ms | 123.3 / 247.2 ms |
| Focal continuation decision latency, median / p95 | 0.50 / 25.06 ms | 0.49 / 24.90 ms |

All 32 pairs had an observed build in both arms. Each arm started with a
road in 22 games and a development card in 10. Roll counts include all
players after setup through the focal action. First-settlement latency is
wall time for the arm-specific scorer, measured after the common planner
proposed its legal action under four-worker concurrency.

There were zero paired wins gained or lost. The descriptive 95% whole-board
bootstrap interval was [0, 0] percentage points because every observed board
had a zero paired win delta. The sample had one changed action, so this
interval gives little information about the effect on future boards. The
forecast improved site predictions but yielded no earlier builds or extra wins
in this pilot. Keep the recipe planner as the default. [Gameplay summary](summary.json)

### Changed first pick

On board 198723104, seat two, the recipe favored vertex 10 over 8 by
24.513 to 24.375. The forecast favored vertex 8 over 10 by 25.181 to
24.819. The three highest-rated recipe pairs for vertex 10 called for
second sites 22, 23 and 49. The model assigned them survival probabilities
of 29%, 31% and 53%, and all three were taken or blocked before the return.
The recipe then selected vertex 3. With vertex 8, the model gave vertex 13
a 74% chance of surviving, and the unchanged second-pick recipe selected it.

Re-scoring this public root without the affordability bonus still favored
vertex 8 under the weighted draft model (24.296 vs. 24.034). Uniform
legal rollouts without the bonus still favored vertex 10 (24.771 vs.
24.462). In the paired games, the recipe built a road after two rolls and
the forecast after six. Both lost, finishing at three and four VP respectively.
[Exact public root, menus and paired outcomes](changed-198723104-seat2.json)

## Reproduction

```sh
uv sync --frozen
.venv/bin/python -m tools.seat_opening_study --role smoke --out runs/seat-opening-smoke
.venv/bin/python -m tools.seat_opening_study --role pilot --out runs/seat-opening-pilot
```

The evaluated source commit is `2b754879`. The runner records the source and verified engine identity, every held-out
draft label and forecast, paired chance streams, all completed cases, and an
exact public observation for each changed first pick. It uses the mixed
opponent table, matches the lineup and chance tape by board and seat, and
checks action and outcome identity when the first pick agrees.
[Pre-run protocol](protocol.json) · [Run manifest](manifest.json) · [Fitted weights](weights.json) · [Full compressed evidence](evidence.json.gz)
