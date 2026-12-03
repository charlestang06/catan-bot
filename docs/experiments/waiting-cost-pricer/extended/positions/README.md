# Would buying the card change the result from this position?

Stock v8 reached the purchase choice on **177 of 384 boards**. The pricer recommended buying the card **seven times** (three of 79 eligible peer positions and four of 98 mixed positions). The earlier recovery rule recommended 122 cards and agreed on five of these seven. All seven price margins were small, from +0.058 to +0.098 projected points. A Knight was the best or tied-best draw in six cases and Road Building was the sole best in one. The pricer forecast almost the same mean lost production on the seven overrides (0.98 resource cards) and on the 170 keeps (0.99). [Every eligible quote and original player view](screen.jsonl.gz)

**Buying the card won four more of 112 paired futures** on the seven positions where the pricer preferred it. The root-level interval includes a disadvantage. Card-first performed better on four boards, tied on one, and performed worse on two. Across these futures it gained 19 wins and lost 15 compared with settling. On sampled settlement recommendations it gained 13 wins and lost 16. [Outcomes and uncertainty](summary.json)

| Positions | Independent boards | Paired futures | Card wins | Settlement wins | Card minus settlement, percentage points (95% interval) |
| --- | ---: | ---: | ---: | ---: | ---: |
| All card recommendations | 7 | 112 | 47 | 43 | +3.57 (−1.79 to +8.93) |
| Card recommendations against v8 peers | 3 | 48 | 14 | 12 | +4.17 (−6.25 to +12.50) |
| Card recommendations against mixed opponents | 4 | 64 | 33 | 31 | +3.13 (−3.13 to +9.38) |
| Sampled settlement recommendations | 24 | 192 | 51 | 54 | −1.56 (−6.25 to +3.65) |

**How sensitive were those same positions to their future rolls and draws?** In a secondary check, we held each position fixed and drew its original number of paired futures with replacement 20,000 times. The seven card recommendations gave **+3.57 percentage points** with a fixed-position 95% interval of **−6.25 to +13.39**. The 24 settlement controls gave **−1.56** (−6.77 to +3.65). Weighting controls by field gave **−1.84** (−7.27 to +3.48), with a recommendation-group difference of **+5.41** (−6.11 to +16.75). This answers how much the observed future paths can vary on these exact boards. The table above measures variation across sampled positions. [Fixed-position results](fixed-futures.json) · [Resampling procedure](fixed_futures.py)

The card's advantage on override positions exceeded its advantage on controls by an estimated **5.41 percentage points** after weighting controls by field population (95% interval −2.20 to +12.77). Most positions led both policies to the same move. Including those exact ties, the estimated pricer gain over stock was **+0.14 points** across the 177 eligible positions (−0.07 to +0.39) or **+0.07 points** across all 384 starts (−0.03 to +0.18). This estimate uses re-drawn futures from each position. The separate complete-game experiment uses the original chance sequences. [Matched position estimates](summary.json) · [Complete-game extension](../games/README.md)

### Site economics

| Positions | Forecast resources lost | Observed resources lost | Forecast two-turn recovery | Observed two-turn recovery |
| --- | ---: | ---: | ---: | ---: |
| Seven card recommendations | 0.98 | 0.96 | 80.1% | 75.0% (84/112) |
| 24 sampled settlement recommendations | 0.97 | 0.73 | 74.0% | 72.9% (140/192) |
| All 177 eligible positions, weighted | 0.99 | 0.74 | 73.0% | 73.2% |

On the overrides the card-first player eventually reached the exact site 99/112 times. Across the population, the mean forecast agreed closely with observed two-turn recovery and overestimated lost production by about a quarter of a card per decision. All-eligible forecasts use all 177 quotes. Observed estimates correct for sampling 12/76 peer keeps and 12/94 mixed keeps, alongside every override. [Complete figures and weights](summary.json)

### Two decisions from opposite sides of the result

* **An Army claim before settling.** On peer board 997786082 the player had four points against a public leader on seven. On turn 63, vertex 32 was affordable. Card-first scored 1.533 projected points versus 1.458 for settlement. The card-first player reclaimed 32 by two own turns in all 16 futures. It won once and settling won none. In the winning pair it drew a Knight, claimed Largest Army on turn 67, settled 32 on 71 and upgraded it on 75. A victory-point draw won the game on turn 87. After settling immediately the player reached seven points and another seat won on turn 81.
* **A point card that cost expansion tempo.** On mixed board 997786259 both alternatives were legal on turn 19 at vertex 9. Card-first scored 1.239 versus 1.174 and won 9/16 versus 10/16 for settlement. Waiting cost **2.50** resource cards per future at that vertex, versus **1.61** forecast. In the illustrated future the agent drew a victory point immediately, acquired 9 on turn 35 and lost on turn 64. Settling on turn 19 let it build four roads on 27, take Largest Army on 39 and reach ten with a city on 43. Across all card-first futures the player acquired 9 eventually nine times. In five others it permanently closed 9 itself by settling next door.

The two illustrative futures are the first winner flip in the indicated direction at each automatically selected position. Individual lines demonstrate how the choices played out on one sequence. The other 15 futures at those roots also count in the estimates. The archive includes equivalent traces of a missed card opportunity at vertex 10 and an advantageous immediate settlement at vertex 52. [Move sequences and four final scores for each branch](cases.json) · [Full paired records](pairs.jsonl.gz)

## How the positions were selected

The panel starts 384 fresh four-player games, evenly split between three v8 opponents and a mixed table with v8, an ore–wheat–sheep specialist and a port specialist. The 384 physical layouts were checked against 3,579 other layouts. On each board, the first eligible purchase is the settlement v8 would actually choose with its full planning history. The focal player has two to six points, a legal blind development card, and insufficient resources in hand for both recipes. Its immediate wins take priority. A captured position includes the player's public observation, the original target and legal menu, and the stored quotes from both rules. [Protocol](PROTOCOL.md) · [Schedule and source identities](freeze.json) · [Screen journal](screen.jsonl.gz)

Every card recommendation receives 16 future chance sequences. For settlement recommendations, a fixed hash selects up to 12 positions in each field, each with eight sequences. Each sequence forces one settlement-first game and one card-first game. The branches share the deck, turn-indexed dice and indexed steals and resume ordinary v8 immediately afterward. Win-rate intervals resample independent positions, keeping all continuations from the same position together. Results for forcible card purchases on controls are stated separately. The estimate for priced versus stock includes the known zero change for every position where they chose the same move. [Sampling and selected boards](selection.json) · [Paired game records](pairs.jsonl.gz)

The model's forecast for a site is compared with resources actually paid to that site up to recovery, either game's end, or the end of the second subsequent own turn. Payments are checked against the native bank and all four hands. Port savings count actual trades where ownership of the new site improved the exchange rate, with ambiguous trades on the final or same-turn recovery excluded. A site is recovered when the focal player buys that exact vertex. [Receipt definitions](../../forks/PROTOCOL.md) · [Independent score computation](analyze.py)

## Reproduction

Run from the repository root. All scorers use the recorded public position and original engine revision. `study.py replay` regenerates both alternatives and every chance sequence for the first selected position of each recommendation type. `cases.py` traces the first paired future going in the illustrated direction at each automatically selected example. It checks terminal scores, winner, exact-site status, dice and deck against the archived branch.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
directory=docs/experiments/waiting-cost-pricer/extended/positions
.venv/bin/python "$directory/study.py" score
.venv/bin/python "$directory/analyze.py" verify
.venv/bin/python "$directory/fixed_futures.py" verify
.venv/bin/python "$directory/study.py" replay
.venv/bin/python "$directory/cases.py"
```

To reproduce the complete collection on the registered schedule, run `study.py screen --workers 3`, then `study.py fork --workers 3`, then `analyze.py verify`. The study also checked all accrued resources, maritime savings, recovery and win counts on 43 earlier off-panel decisions before analyzing the new futures. The JSON writer was adjusted to encode singleton card-face win counts as integers. All numeric values were compared with the original output and matched. [Registered scoring source digest](analysis-lock.json) · [Serialization verification](count-format.json)
