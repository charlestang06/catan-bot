# Which resource does a defensive steal have to remove?

A robber move changes the victim, the resource received and the tile producing on later rolls. The earlier all-rival forecast drew one stolen card in each of 24 simulated hands. On board 811210084, it estimated the next rival could win on a development draw in 2/24 worlds whichever victim was robbed. On board 811270034, it missed the line that took Longest Road with two paid roads. Those two mistakes motivated this experiment. [Prior defense results and original game traces](../../v8-routes-to-ten/defense/README.md)

## Fresh matched games

**Each policy won 21/64 games. Both alternatives rescued one peer game and lost one mixed game.** The two hand-weighting rules produced identical actions and offers across all 64 boards. Each examined 59 robber decisions on 30 boards and changed an action on eleven. Four changes switched only the tile, one switched only the victim and six switched both. At seven of the eleven changed decisions, weighting hands left the estimated reduction in rival risk identical to the reported precision. At the other four the difference was under 0.42 percentage points. Neither gained nor surrendered the focal player's first return turn after the steal. The paired win-rate difference was zero, with a board-bootstrap 95% interval of −4.69 to +3.16 percentage points and a one-sided exact sign-test probability of 0.75. The 96 fresh reserve layouts remain unused. [Registered schedules](freeze.json) · [Counts and intervals](screen-summary.json) · [All game outcomes and exact moves](screen-games.jsonl.gz)

| Opponents | Boards | Stock wins | Uniform wins | Belief-weighted wins | Changed boards |
| --- | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 32 | 7 | 8 | 8 | 4 |
| V8 and two specialists | 32 | 14 | 13 | 13 | 7 |

On peer board 811320000, both players robbed seat 2. Moving from stock's hex 3 to hex 2 reduced the estimated chance of third-in-order seat 3 winning before the focal player's next turn from 18.0% to 2.6% under the belief-weighted model. Stock lost to seat 1 on turn 75. The experimental player won on turn 70. On mixed board 811320057, stock stole from seat 2 and won on turn 70. The new policy stole from next-to-act seat 1, cutting its modeled win chance from 24.7% to 11.9%. Seat 1 ultimately won on turn 75. Each isolated decision changed the later game after v8 regained control. [Decisions, per-seat projections and full scores](screen-games.jsonl.gz)

The first two naturally changed roots each received two additional matched dice and steal futures. Stock and both variants won the same one of these four continuations. This includes the same-tile victim change on 811320007 and the original fresh rescue on 811320000. Across the two additional futures from the rescue position, neither switched the focal winner. These four comparisons share two boards. [Additional native continuations](fresh-forks.json)

## Two prior tournament-agent losses reconstructed

**Buying the winning point.** The next rival on 811210084 held two wood, two sheep and one wheat at the steal. Its actual roll brought its hand to four wood, two sheep and one wheat if left alone. Four wood bought ore at the bank, leaving sheep, wheat and ore to fund the winning card. Stealing wood would remove its 4:1 exchange. Stealing wheat would remove its ability to pay. Stealing sheep would leave one sheep and the entire purchase intact. Conditional on the actual holdings and subsequent production, robbing this rival blocks the payment with probability 3/5. Stock took wheat and won on turn 72. The prior policy took ore from another player and the next rival won on turn 69. Both new policies kept the stock choice, but neither attributed a winning draw to that seat under either robber choice. Their choice preserved the win without correctly pricing the opportunity. Three of the 24 sampled worlds gave that rival the actual two hidden victory points. The actual hand occurred among sixteen sampled compositions. No combination with the sampled dice produced the witnessed purchase. Reweighting those same worlds could not recover a missing branch. [Exact resource-by-resource test and native actions](anchor-cases.json)

**Taking Longest Road.** On board 811270034 the model found the exact road sequence the previous forecast missed, edges 30 and 31. The next rival's estimated chance to win was 26.4% after stock robbed it on hex 8 and 37.6% after the previous policy robbed a different player on hex 14. Both new players kept the victim and moved the robber to hex 7, where they estimated that chance at 15.7%. In the simulator that rival won on turn 88. It had won on turn 84 against the previous intervention, while stock won on turn 91. With the actual Year of Plenty and the other holdings fixed after the roll, either wood or wheat could have been stolen without removing the mathematical ability to finance two roads on either historical branch. The tile changed production as well. Naming the right roads and victim did not give the right ranking of the legal tiles. [All 21 choices per board, forecast components and resulting games](anchor-cases.json)

## How well does the public hand estimate recover buying power?

On the first qualifying robber decision from each of 30 fresh stock boards, we predicted whether the next seat could pay the ordinary development-card price after the actual stock steal, including port exchanges. A referee checked the private holdings immediately after the native action. The replay matched stock's full action hash on every one of the 64 scheduled boards, including those without an eligible decision. This measures current purchasing power. A player might lack the score, the opportunity or the desire to make that purchase. [Diagnostic definition](AFFORDABILITY.md) · [All predictions and referee labels](buying-power.json)

| Positions | Actual funded purchases | Mean estimate, uniform / weighted | Brier error, uniform / weighted |
| --- | ---: | ---: | ---: |
| All eligible boards | 4/30 (13.3%) | 14.9% / 14.7% | 0.05824 / 0.05789 |
| Next player showing seven or more | 1/5 (20.0%) | 20.0% / 20.0% | 0.00000 / 0.00000 |
| Next player was the victim | 0/8 | 14.2% / 14.3% | 0.10555 / 0.10695 |

Across all thirty boards the paired 95% interval for weighted minus uniform Brier error was −0.00228 to +0.00112. The two estimators produced almost the same predictions. The eight actual victims show why estimates on all hands can look adequate while still obscuring the marginal impact of robbing the player who moves next. Among these eight, both forecasts expected about one funded hand in total and the referee found none. The five high-score positions are too few to estimate late buying power reliably.

## What the experimental players do

At a legal robber decision with a rival showing at least seven points, the player retains v8's ordinary move unless a different legal target lowers the modeled probability of a rival win before the next focal turn by at least four percentage points. It also requires the next seat's win probability to stay level or fall and the current focal win probability to stay level or rise. It can change one robber action per game. In an actual match, all other offers and moves use the released planner. The native evaluation can run either player directly with `StealPlanner(active="uniform")` or `StealPlanner(active="belief")`. [Player and frozen decision rule](experiment.py) · [Preregistered panel and confirmation criteria](PROTOCOL.md)

Both players generate the same 24 jointly feasible public hand and card configurations. For each legal robber action and victim hand, they integrate every possible stolen resource at its exact multiplicity in that hand. They share the same subsequent dice draws, use finite holdings to compute remaining bank stocks and apply the ratio of each seat's ports. The uniform player gives each sampled configuration equal weight. The belief-weighted player mixes that uniform distribution equally with weights from the public resource tracker's means and variances. Both can see the acting player's own cards. Game outcomes, referee hands and future native dice are excluded from decisions. [Forecast and enumerated payments](steal.py)

Each simulated seat first looks for a deterministic finish. When a funded purchase could bring it to ten by drawing a victory point, it selects a payment before evaluating the face. Eligible options include direct purchases, bank exchanges, Year of Plenty, Monopoly using a public-production declaration, two legal roads that take Longest Road, and an eligible Knight that takes Army. One card can be played per turn. The forecast debits the costs and integrates the conditional victory-point odds among undealt cards. A final purchase can therefore be feasible yet yield little probability of winning. The four-turn projection treats the board geometry as fixed and skips domestic trade, routine nonwinning builds and later robber movements. It assumes a seat will execute a terminal purchase it can finance and does not simulate ordinary intervening expenditures. Its hidden-card sample is finite. Its hypothetical choices approximate how an opponent would actually spend its cards. [Controlled resource, finite-bank and purchase checks](mechanics.json)

## Reproduction

Use release gameplay sources at `262e7104` and the project interpreter. Run the scripts from the repository root. `experiment.py run --workers 4` regenerates the complete panel from the frozen layout schedules. The replay commands also check native traces, deck identity and the first altered legal move.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
lane=docs/experiments/v8-tactical-decisions/robber
.venv/bin/python "$lane/experiment.py" replay
.venv/bin/python "$lane/diagnostics.py" check
.venv/bin/python "$lane/affordability.py" replay
.venv/bin/python "$lane/forks.py" replay
.venv/bin/python "$lane/mechanics.py" check
```
