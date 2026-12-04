# Which award edge leaves the best next purchase?

**Retain stock v8.** The original continuation policy matched all 48 stock histories and won 19. Tightening its public bank estimate changed one of 32 other games and left both players at six wins. Forcing both tied alternatives on one selected board found one win on an alternate future, but neither rule met its fresh-board advancement criterion. [First screen](screen-summary.json) · [Ledger screen](ledger-screen-summary.json) · [Forced directions](tie-forks.json)

This player intervenes after v8 has decided to spend a wood and a brick to take Longest Road. It compares legal edges that earn the same two points with the same current trail length. For every edge it lets a rival try a funded one- or two-road claim or a direct settlement cut. The focal reply can finance up to two more roads, settle a connected site, upgrade an existing settlement or keep the award without spending. Both the road and the eventual building must fit the same hand. [Experimental player](policy.py) · [Registered assumptions and advancement criteria](PROTOCOL.md)

Thirty-two shared dice paths supply public building income at two and four more own turns. The model looks at the best focal reply to the most damaging affordable single-rival attack. Each focal continuation earns two points for holding or regaining the award and one for a new settlement or city, plus the building's additional nominal production per roll. The award owner keeps a tie. The rule averages these values, and a unique advantage of 0.05 is required to change an edge. Ordinary v8 makes all later purchases. [Schedules and source fingerprint](freeze.json)

## Fresh games

Stock and the experimental player won the same **19/48** games. The complete action and offer histories were identical. Both won 8/24 games in the peer field and 11/24 in the mixed field. Stock made 260 paid road purchases. Twenty-two took the award, eighteen offered equivalent edges and twelve menus were eligible for pricing. All twelve had been the last step in a funded stock plan. The eligibility checks and paired paths use the same rules as the prior equal-edge study. The 64-board confirmation criterion was missed. With zero focal reversals on 48 physical boards, the exact one-sided 95% upper limit on their frequency in comparable assignments is 6.05%. [Frozen whole-game results](screen-summary.json) · [Every legal comparison](screen-games.jsonl.gz)

Stock ranked best on eleven of twelve evaluated boards, including nine boards where every edge tied. At the remaining menu two edges tied for best and were each 0.431 points above stock. Requiring a unique leader kept the original edge. Dropping just the 0.05 change threshold would have left every choice identical. The earlier site-based rule would have changed three of these twelve edges.

At turn 42 on mixed board 811350025, roads 40, 42, 43 and 45 all took the award and raised the focal score to six. Stock chose 40. The model gave 42 and 43 a continuation value of 2.141 and projected award retention of 87.5% at two own turns and 75.0% at four. For 40 and 45 it gave 1.710, 59.4% and 56.3%. Every edge projected settlement 13 most often when a settlement was chosen. The earlier site-only price also tied 42 and 43, naming vertex 33 in both directions.

Both tied edges were then played on the same original and two new continuations, starting at that decision with the same shuffled deck. All three branches lost the original on turn 57 with six points and settled vertex 32 on turn 46. Stock and edge 42 also lost both new continuations. Edge 43 lost the first new continuation and won the second on turn 58. On that tape all three branches settled 32, 13 and 40 in the same order. Edge 43 also settled 35 and ended holding Longest Road with ten points. The other two ended with seven and neither held the award. Thus two roads tied by the model led to a different winner under one identical continuation. The two new chance sequences condition on one selected board. Exact two-sided 95% binomial intervals on the conditional win frequencies are 0–84.2% for zero wins in two, and 1.3–98.7% for one in two. The original tape supplied the case and is excluded from those intervals. [Forced moves, post-road settlement histories and terminal award](tie-forks.json) · [Native continuation runner](fork_ties.py)

## Archived decisions

At the four previously published road decisions the player kept the ordinary road in every case. That preserved the one stock win at 811303062. It also kept the three stock losses where the earlier site-based rule had recovered the game. Its tied modeled continuation scores did not identify the eventual difference in award ownership.

| Board | Stock / site-based / new edge | What the new model saw |
| --- | --- | --- |
| 811260029 | 34 / 30 / 34 | All four edges scored 2.00. The model projected no new building and always retained the award. |
| 811300029 | 8 / 33 / 8 | All three edges scored 2.00 and retained the award in every modeled continuation. |
| 811300047 | 55 / 61 / 55 | Ten displacing replies were affordable in at least one scenario. The projected award fractions were the same across all four edges, 56% at two own turns and 91% at four. |
| 811303062 | 13 / 32 / 13 | All four edges scored 2.044 with 69% and 72% award ownership. Stock won the real game by regaining the award much later. |

The original whole-game stock traces matched for all four positions. The preregistered archive suffixes required a changed choice, so the first rule generated zero additional continuations. The loss on 811260029 illustrates the horizon limit. Stock picked its road on turn 36 and lost on turn 63. The earlier edge eventually connected site 26 after first settling 24. [Four fixed decision roots](archive-games.jsonl.gz) · [Outcome receipts](archive-summary.json) · [Previous road replay](../../v8-tactical-decisions/roads/README.md)

## How much is actually known about the bank?

The first player uses the generic public bank floor in the current-turn planner. On board 811260029 that floor was zero for all five resources. The public ledger, however, establishes the exact remaining bank as 17 wood, 14 brick, eight sheep, 17 wheat and 15 ore. The generic floor suppressed an affordable building in the projection. We therefore froze a second arm that tightens only the bank floor, using prior public bounds on every opponent's cards and the total in the bank. Two of the four archived positions determined each resource exactly; the other two supplied strictly tighter intervals. These bounds require no access to the referee's hands. [Secondary design](LEDGER.md) · [Source and schedule](ledger-freeze.json)

At 811260029 the tighter floor raised every candidate's score from 2.00 to 3.026. On 811300029 the change was 2.00 to 2.910. On 811260029 each edge chose a settlement in 15 of the 64 horizon and dice combinations. The most frequent site under each was vertex 24. Stock built 24 on turn 40, and the earlier winning road-30 branch also built 24, on turn 56. On 811300029 each edge chose a settlement 19 times, and its most frequent site, 1, was the next settlement on both native branches. The tighter input explained the common purchase but gave no edge a directional advantage. At 811300047 the model estimated 75% and 100% award ownership after two and four own turns on every admissible edge. At 811303062 those values were 69% and 78%, again identical across edges. All four full-game choices still matched stock. [Prices, bank intervals and resulting games](ledger-archive-summary.json)

The tighter public ledger rule and stock won **6/32 fresh games**. Both won 2/16 against peers and 4/16 at mixed tables. There were 159 paid stock roads, fourteen award captures, ten equivalent menus and eight priced decisions. The rule changed one move and neither gained nor surrendered a focal win. A zero-flip sample of 32 yields a one-sided 95% upper bound of 8.94% on reversal frequency on comparable boards. The secondary 64-board reserve stayed closed. [Secondary whole-game summary](ledger-screen-summary.json) · [All forecasts and outcomes](ledger-screen-games.jsonl.gz)

On mixed board 811357005, seat 2 chose edge 32 on turn 28 instead of stock's 13. Both edges projected certain award retention at both horizons. Across the 64 horizon and dice combinations, the model chose a settlement 52 times after 32, compared with 41 after 13. Edge 32 scored 2.970 against 2.785 for 13. Both named vertex 13 as the most frequent settlement, but only stock actually built it, on turn 36. The player that chose 32 instead settled 26 on turn 32 and 2 on turn 40. Stock kept the award and lost with nine on turn 82. The alternative also kept it, losing with eight on turn 78. The difference in modeled value came from the purchases reachable after the edge. The award forecast was identical for both.

## Did the modeled holder actually keep Longest Road?

The first of the twelve priced stock menus on each of the twelve eligible fresh boards supplied a decision to evaluate. For the edge actually played, each forecaster predicted the fraction of its 32 income paths in which the best reply kept or reclaimed the award. We replayed the stock game to observe actual ownership at the end of the second and fourth subsequent focal turns. A game that finished before the complete target turn contributed no label for that horizon. All twelve full native histories matched their archive. [Decisions and observed award holders](ownership.json) · [Measurement](ownership.py)

| Later ownership | Completed boards | Actual focal holders | Mean projected, generic / ledger | Mean squared error, always retain / generic / ledger |
| --- | ---: | ---: | ---: | ---: |
| End of second own turn | 10 | 9 | 91.6% / 74.4% | 0.100 / 0.127 / 0.282 |
| End of fourth own turn | 7 | 6 | 99.1% / 85.3% | 0.143 / 0.1434 / 0.286 |

The tighter ledger exposed more funded attacks. On these few realized games the worst-case rival responses were a poor forecast of ordinary play. Averaging the ledger predictions at four turns yields 85.3%, near the observed 85.7%; the relatively high board-level error shows that agreement in the average did not identify the right vulnerable boards.

## Forecast assumptions

Future rolls use the same public board production for every alternative until the cutoff. Public hand bounds produce a representative rival holding. Each rival can spend its hand on the single attack under consideration. The model does not make all three rivals' actions occur in sequence, model non-award blocking attacks, or observe future thefts, trades, discards or card faces. The focal side can react to the modeled attack with full knowledge of the new public geometry. Actual v8 can spend the hand differently. An award fraction measures how often the modeled reply still holds the award on the 32 paths. A strategic worst-case calculation need not be calibrated as a probability of ordinary play.

## Reproduction

Use the isolated stock gameplay checkout described in the parent report, with the prior tactical study and this experiment copied into it. Set the repository Python path and use the project's installed interpreter.

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-road-continuations/award
.venv/bin/python "$lane/run.py" run --stage screen --workers 2
.venv/bin/python "$lane/run.py" run --stage archive --workers 2
.venv/bin/python "$lane/run.py" run --stage futures --workers 2
.venv/bin/python "$lane/run.py" replay --stage screen
.venv/bin/python "$lane/ownership.py" run --workers 2
.venv/bin/python "$lane/fork_ties.py" run --workers 2
.venv/bin/python "$lane/ledger.py" run --stage archive --workers 2
.venv/bin/python "$lane/ledger.py" run --stage screen --workers 2
```

Use `check` to audit a saved journal. The `replay` mode also replays one representative complete native pair and checks its full trace and outcomes.
