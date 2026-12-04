# Midgame routes to two more points

## What tournament players converted

For each seat on each board, start on its first own turn at exactly four, five or six visible points. Stop when it gains two net visible points or the game ends. The same seat can appear once in each score row. The deadline includes the current turn and the next three own turns. [Replay counts](human-routes.json) · [Reconstruction](human_routes.py)

| Starting visible score | Seats reaching the start | Reached two more before game end | Reached two more by deadline | Median own turns among conversions |
| ---: | ---: | ---: | ---: | ---: |
| 4 | 386 | 331 | 138 | 4 |
| 5 | 297 | 208 | 133 | 3 |
| 6 | 253 | 126 | 84 | 2 |

From four, settlement then city accounted for 67 of 331 conversions and city then settlement for 58. Two consecutive cities accounted for 25. From six, 36 of 126 conversions came directly from Longest Road and nine directly from Largest Army. A settlement then city accounted for 32, two cities for 15 and a city then settlement for 12. Hidden points can end the game before a player scores two further visible points. Post-setup building coordinates and legal alternatives are absent from this human archive. These counts describe the order of public scoring events. They cannot establish which settlement became a city, how often a declined option would have won, or how long an unrecorded road neutralization lasted. [Championship source and score reconstruction](../../v8-mid-late-priorities/championship/README.md)

The opponent's score changed how much time was available. Starting on six, 69 of 108 seats reached eight visible with all rivals below seven, compared with 57 of 145 when a rival already showed seven. Within the three-turn deadline those figures were 37 of 108 and 47 of 145. Most of the difference came from conversions that took longer than three own turns. [Counts by rival pressure](human-routes.json)

In game `-NrgglH1uzwU8jLewndv`, seat 4 entered its turn on four visible points. On its next turn it built a city and then a road (events 261–262). Two own turns after that, it exchanged three sheep for brick and built a settlement (events 309–310). The recorded final scores in seat order were 3, 5, 6 and 10. That chronology motivates evaluating how an upgrade changes expansion timing. The published log does not identify the upgraded tile income or establish that the road connected the final site. [Tournament replay](https://twosheep.io/replay/-NrgglH1uzwU8jLewndv)

## What the experiments compare

The fresh-board study chooses among the currently legal first steps toward two cities, an exact settlement then city, or a demonstrable award. One branch changes only the initial action. A second branch also rechecks the nominated steps against the native menu for three more own turns. The simulator player knows its own hidden points and uses its actual total for eligibility. The replay cohort can use only publicly visible points. No hidden rival hands or future rolls enter the selection. [Protocol](PROTOCOL.md) · [Candidate](candidate.py) · [Balanced board assignments and source hashes](freeze.json)

The separate city-first study holds the stock city purchase fixed and tests the location of the upgrade. It prices an exact future settlement and any necessary access road, then compares the stock upgrade, the alternate upgrade, and the alternate upgrade with bounded pursuit of that settlement. All three arms receive two matched environmental futures on each changed root. [City-to-settlement protocol](CITY-TO-SITE.md) · [Study](city_to_site.py) · [Archived assignments and source hashes](city-to-site-freeze.json)

## Fresh-board result

| Field | Boards | Boards with priced alternatives | Changed boards | Stock wins | Change one action | Follow the target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Three v8 opponents | 48 | 19 | 8 | 6 | 6 | 6 |
| Mixed opponents | 48 | 22 | 5 | 17 | 16 | 16 |
| Total | 96 | 41 | 13 | 23 | 22 | 22 |

Both variants lost the same stock win and gained zero, a difference of −1.04 percentage points with a descriptive 95% paired board-bootstrap interval of −3.13 to 0.00. Neither qualified for the reserved 128-board confirmation. Six first changes occurred at four own points, five at five and two at six. Eleven of the thirteen overrides selected Longest Road, eight requiring two roads and three requiring one. The other two selected settlement then city. Four later actions changed on four boards when the policy pursued its target. Neither variant improved the focal player's final point total on any changed board, although final scores also depend on when another seat ends the game. [Screen summary](screen-summary.json) · [Paired 96-board journal](screen-games.jsonl.gz)

On board **811220013**, simulator seat 2 had five points on turn 40. Stock built road 69, settled vertex 50 on turn 44, and won with ten. The route policy built road 28. With follow-through it built the promised road 6 on turn 44 and took Longest Road, reaching seven while stock was still on six. Stock took Longest Road on turn 52 after expanding. Each branch retained the award through its own finish. The follow-through branch lost with nine, and the one-action branch lost with eight. On board **811220000**, both challengers took the award two own turns earlier than stock. All three branches lost it to seat 2 on turn 76, and all three lost the game. [Full case actions, award transfers and scores](cases.json)

## City then named settlement

All 64 archived stock traces reproduced. Eighteen first city decisions qualified, eleven in the peer field and seven in the mixed field. The criterion changed a single mixed-field upgrade. At turn 38 on board **999342433**, both forecasts named the already-connected settlement at vertex 33. Stock's city at vertex 15 had 13 production pips and forecast 2.406 own turns to afford settlement. Moving the city to vertex 11, with seven pips, forecast 2.125. Stock acquired the target one own turn later on both tapes. The alternate city took two turns on the first tape and one on the second. Each of the three branches won both futures. Explicit pursuit changed zero actions. Two outcomes from one position give very limited evidence about average wins. No one-road access alternative cleared the change threshold in this sample. [Fork results](city-to-site-summary.json) · [All 64 roots and outcomes](city-to-site-games.jsonl.gz)

The release should keep its current purchase choices. A further experiment could value the position after the second point, with the chance of still holding an award and the production available to pay for the next build. Measure final wins alongside time to the second point and record both the intended destination and actual scoring route. City-first expansion needs more naturally contested roots before drawing conclusions about a site selector.

## Reproduction

Run these commands from the repository root. Use `run` on any of these scripts to regenerate its journal or report. The shared schedule helper was reformatted before simulation. Both versions produced identical assignments on all 224 primary and reserved boards.

```sh
study=docs/experiments/v8-strategic-continuations/midgame
export PYTHONPATH=src:.
.venv/bin/python "$study/study.py" replay
.venv/bin/python "$study/city_to_site.py" replay
.venv/bin/python "$study/cases.py" check
.venv/bin/python "$study/human_routes.py" check
```
