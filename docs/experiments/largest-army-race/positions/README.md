# Does buying a card win the race for Largest Army?

**Buying a card secured Army more often, while the immediate settlement accelerated the next city.** On the eight fresh positions with at least two Knights already played, card-first ended the game with Army **26/64** times, compared with **15/64** for immediate settlement. It built a city within four subsequent own turns **21/64** times, against **38/64** for settling. Both orders won **24/64**. [Outcomes and position-clustered intervals](summary.json)

Of **128** fresh starts, **54** reached the purchase. The detailed four-turn Army forecast applied to six positions. The candidate and the released waiting-cost pricer both bought in two positions and both settled in 50. Each policy bought once where the other settled. The 28 selected roots include all six where the Army forecast ran, all eight with at least two Knights played, and 20 with fewer. Both interventions were decided before their subsequent draws. [All quotes](quotes.jsonl.gz) · [Sample assignment](selection.json)

| Candidate vs released decision | Selected positions | Paired futures | Wins settling first | Wins buying first |
| --- | ---: | ---: | ---: | ---: |
| Candidate alone bought | 1 | 8 | 4 | 4 |
| Released pricer alone bought | 1 | 8 | 0 | 0 |
| Both bought | 2 | 16 | 14 | 15 |
| Both settled | 24 | 192 | 45 | 42 |
| All selected | 28 | 224 | 63 | 61 |

Across the two disagreements, the same focal outcomes occurred on all 16 paired futures. Both policies shared the one additional win against stock from the two jointly recommended buys. After weighting back to all 128 starts, the candidate's estimated advantage over stock was **+0.10 percentage points** (95% interval holding the selected boards fixed and resampling chance, **−0.20 to +0.39**). It equaled the released pricer on those futures. Across the deliberately enriched 28 positions, forcing the card independently of either policy changed the win rate by **−0.89 percentage points** (95% position interval **−8.04 to +6.70**). [Cell counts and estimates](summary.json)

| Prior Knights played | Purchase | Futures | Took Army by four own turns | Had Army at game end | Built a city by four own turns | Wins |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Fewer than two | Settle | 160 | 0 | 6 | 75 | 39 |
| Fewer than two | Card | 160 | 4 | 18 | 58 | 37 |
| Two or more | Settle | 64 | 3 | 15 | 38 | 24 |
| Two or more | Card | 64 | 15 | 26 | 21 | 24 |

### Where the two pricers disagreed

* **Vertex 36, peer table, turn 45.** The focal player had four points and two played Knights. Army was unclaimed, and a rival had eight visible points. The released pricer favored buying by 0.071 points. The four-turn forecast preferred settling by 0.086. Even conditional on drawing a Knight, buying gave the focal player a projected 53% Army-claim probability versus 47% after settling then buying later. The forecast put the chance of a rival finishing within four own turns at 66% either way.
* **Vertex 39, mixed table, turn 62.** The focal player had five points and three Knights played. The rival on seven visible points held Army. The released card margin of +0.022 fell below the 1/32 purchase cutoff. The candidate chose the card at +0.252, with a public Knight probability of 40%. Conditional on that Knight it forecast an Army transfer in all 32 scenarios and four-turn retention in 30/32, compared with 25/32 if settling and buying later. [Player information before each decision](screen.jsonl.gz) · [Per-branch public forecasts](quotes.jsonl.gz)

| Observed at these two roots | Vertex 36, settle | Vertex 36, card | Vertex 39, settle | Vertex 39, card |
| --- | ---: | ---: | ---: | ---: |
| Focal wins out of eight futures | 0 | 0 | 4 | 4 |
| Took Army by the fourth subsequent own turn | 0 | 3 | 1 | 5 |
| Owned Army when the game ended | 0 | 3 | 1 | 5 |
| Built a city by the fourth subsequent own turn | 2 | 2 | 6 | 2 |
| A rival won by that deadline | 5 | 7 | 4 | 1 |

At vertex 36, another seat claimed the vacant Army on turn 48 in all 16 continuations. Three of the eight card-first futures later took it back, but the same rival won every game. At vertex 39, all four first-draw Knights transferred Army from the leading rival on turn 66, the earliest legal opportunity. In one of those pairs, settling built a city at vertex 39 on turn 70 and the incumbent won on turn 76. Buying the Knight stripped the incumbent of Army but a *different* opponent won on turn 83. In another pair, buying the Knight won four turns sooner. Each policy won the same four focal futures. [Paired score, city and Army transfer records](pairs.jsonl.gz)

### Did the forecast describe the resulting position?

Six positions received a detailed Army projection. In their 48 card-first futures, 22 drew a Knight. The candidate's four-turn forecast for this specific draw was close to observed Army control. Its economic follow-up was much more optimistic. Stock v8 continued spending after the forced purchase and sometimes chose a different route. Four observed focal finishes also fell beyond what the forecast represented. [All conditional predictions and observations](summary.json)

| Event by end of fourth subsequent own turn | Forecast conditional on Knight | Actual, on 22 Knight draws |
| --- | ---: | ---: |
| Started without Army and gained it | 58.1% | 12/22 (54.5%) |
| Held Army | 79.3% | 17/22 (77.3%) |
| Built a city | 58.8% | 6/22 (27.3%) |
| Secured the exact deferred site | 92.3% | 13/22 (59.1%) |
| Focal player reached ten | 0.0% | 4/22 (18.2%) |
| Rival reached ten | 14.9% | 4/22 (18.2%) |

## Positions and continuations

The panel contains 128 independently assigned four-player boards, balanced over two opponent fields and four seats. The peer field has three v8 opponents. The mixed field has one v8 player, an ore–wheat–sheep specialist and a port specialist. Each saved observation is the first exact settlement stock v8 chose when buying a blind development card was also legal and the hand could not pay for both. The released pricer's same point and immediate-finish restrictions apply. We collected the root using its complete game and planner history. [Registered method](PROTOCOL.md) · [Fresh board assignments and source hashes](freeze.json)

The sample deliberately includes different purchase recommendations, players with fewer than two Knights played, and players with at least two already played. Each selected position has eight matched continuations per purchase. Both branches retain the same four players' hidden hands, the same underlying chance tape, and stock v8 after the first move. The initial remaining deck is shuffled on each tape. Dice are indexed by public turn and steals by turn and occurrence. The simulator determines the winner and all four terminal scores. Every pair is checked for matching deck and shared rolls. [Exact selection probabilities](selection.json) · [Public quotes before play](quotes.jsonl.gz) · [Paired game records](pairs.jsonl.gz)

Award changes are observed after each native action and checked against the played Knight and the previous owner. We record the whole chain of transfers, each focal city and the first action that captures or rules out the intended vertex. Time runs in individual players' turns. Four subsequent focal turns are 16 table turns after the decision in this four-player game. Terminal possession is carried forward for games that have already ended at that deadline. Claim-time and city-time medians include only continuations where the event actually occurred. [Event recorder](forks.py) · [Scorer](score.py)

The primary interval for each paired effect resamples complete positions. The separate fixed-position interval resamples each position's matched chance tapes. Population estimates weight by the full number of eligible positions per sampling cell. Cell sizes and the 128-start mix are held fixed in this secondary calculation. Agreements contribute zero to the difference between policies. Each disagreement occurred once in its sampling cell. Each of its eight paired futures also gave the same focal win outcome. Consequently both empirical candidate-minus-released intervals collapse to zero. Other boards and other chances can generate additional results. The independently drawn whole-game panel tests the competitive effect from setup. [Registered full-game comparison](../arena/PROTOCOL.md)

The candidate's detailed Army forecast is conditional on the blind purchase producing a Knight. A secondary check matches that branch to card-first continuations that actually drew a Knight, using only roots where the candidate ran its four-turn Army model. Its forecast and observed rates are both averaged over the same draws. This conditional comparison can diagnose the value assigned to that card face. The purchase-order and policy results include every card face. [Public forecast and corresponding outcome definitions](score.py)

## Reproduction

Run at the repository root using the locked Python environment.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
p=docs/experiments/largest-army-race/positions
.venv/bin/python "$p/score.py" --verify
.venv/bin/python "$p/forks.py" verify
```

The independent replay regenerates both complete branches on all eight tapes of the first sampled board in each observed direction of policy disagreement and one agreement. To reproduce the journals in collection order, run `screen.py screen`, `forks.py select`, `forks.py run` and `score.py` in that directory with the same environment and registration receipts. [Candidate source and collection receipt](candidate-lock.json)
