# Paired action effects on planner disagreements

The holdout supplied 34 exact disagreements on 10 of 12 boards, including 11
decisions with a useful bank exchange, a legal development purchase, and END.
The short public search and TRAIN action-kind means both reduced measured
utility regret by about .09 versus the raw planner. Both board intervals
crossed zero. Actual focal scoring gains were smaller and uncertain. The
disagreements mostly started from a raw BUY, which limits what these data say
about choosing between the other actions. No network was fit.

## Decision population and capture

The study followed the raw public turn planner against three heuristics with
domestic offers disabled on the corrected simulator. One focal seat per board
rotated by seed. At each focal post-roll decision, the slate included END and
the exact BUY if legal. It nominated at most one exact legal bank exchange,
requiring that it reduce the nearest available city or connected-settlement
recipe deficit. TRADE needed a positive point-build estimate under the public
probe, and either END or TRADE needed a positive estimate. The probe checks
same-turn opportunities and eight fixed four-roll paths, holding geometry and
robber fixed. It permits a direct build or one more exchange and credits BUY
with the initial VP-card prior. A public immediate-win or paid-build route
proof excluded the decision.

Raw and short search had to choose distinct exact actions on the same slate.
When raw shared the highest probe score, it counted as an agreement. Selection
kept at most one disagreement per turn and two per slate type per board,
ordered by occurrence. All selection on a board finished before its first
paired continuation. The TRAIN split used seeds 169130000–169130015, and its
action-kind means were frozen before holdout seeds 169130100–169130111 ran.

| Source count | TRAIN | Holdout |
| --- | ---: | ---: |
| Completed source games | 16 | 12 |
| Focal post-roll decisions / turns | 742 / 348 | 599 / 284 |
| Legal TRADE / legal BUY / both legal | 266 / 103 / 54 | 200 / 99 / 46 |
| Useful TRADE nominees / full slates nominated | 165 / 33 | 127 / 30 |
| Passed route and win filters with TRADE / BUY / both | 101 / 84 / 31 | 90 / 79 / 26 |
| No nominee / no geometry / no plausible build route | 507 / 0 / 76 | 403 / 3 / 46 |
| Excluded public win proofs | 5 | 4 |
| Exact shortlist agreements / off-slate raw choices | 43 / 50 | 36 / 49 |
| In-slate disagreements before turn and slate limits | 61 | 58 |
| Selected disagreements / contributing boards | 40 / 15 | 34 / 10 |
| Selected END–TRADE / END–BUY / all three | 7 / 17 / 16 | 5 / 18 / 11 |
| Corrected-engine continuations | 384 | 316 |

Of the 49 holdout off-slate choices, 16 were a different exact bank trade.
Nine of those faced the nominated trade as the short-search pick and seven
faced END. The other 33 were actions from outside the slate's kinds, including
14 Knight plays, nine roads, three cities, two settlements, two Road Building
plays, two Monopoly plays, and one Year of Plenty play. These 49 observations
have exact-action audit records and no comparative labels. The selected
holdout disagreements were BUY to END (26), BUY to TRADE (3), TRADE to END
(4), and END to TRADE (1). Raw chose BUY at all 11 complete slates.

## Held-out action quality

After each forced root, the continuation used the full legal menu and raw
focal policy through the remainder of the current turn and through the end of
the next focal turn or a winner. There were four paired futures per root.
All branches shared the realized checkpoint, including hidden hands and deck
order. Dice, robber steals, and opponent decision randomness shared keys
across actions. The same saved deck was used in the four futures, and each
actor's policy got its own legal view. The root scorer used the focal view
with bank and inferred beliefs removed.

The objective was a feasible or realized focal point minus half an observed
rival point gain and one rival win. For each alternative kind, TRAIN averaged
paired effects versus END within board and then across boards. Those means
were +.1174 for TRADE (23 effects across 11 boards) and −.1222 for BUY (33
effects across 15 boards). They imply selecting the nominated TRADE whenever
present and otherwise END on this slice. The raw ranking credits its selected
action and ties the other ranks. The short search ranks by its public scores.

Regret measures the gap to the best measured action on the same root. Rates
and regret average equally across boards with eligible roots. Pair credit
uses measured non-ties, with half credit for a predicted tie.

| Holdout scope and method | Utility regret ↓ | Utility pair credit ↑ | Actual focal point rate ↑ | Actual point regret ↓ | Actual point pair credit ↑ |
| --- | ---: | ---: | ---: | ---: | ---: |
| All slates, raw | .1990 | 14 / 41 | 48.1% | .1292 | 12.5 / 32 |
| All slates, short search | .1083 | 27.5 / 41 | 46.0% | .1500 | 19 / 32 |
| All slates, TRAIN kind means | .1063 | 26 / 41 | 49.2% | .1188 | 20 / 32 |
| Complete slates, raw | .3203 | 8 / 25 | 40.6% | .2188 | 5.5 / 18 |
| Complete slates, short search | .1328 | 17.5 / 25 | 46.9% | .1563 | 12 / 18 |
| Complete slates, TRAIN kind means | .0938 | 18 / 25 | 54.7% | .0781 | 13 / 18 |

Across all slates, utility gain versus raw was +.0906 for short search
(95% board bootstrap [−.0271, .2042]) and +.0927 for kind means
([−.0157, .1927]). Actual focal point rate changed by −.0208
([−.1459, .1083]) and +.0104 ([−.1104, .1271]), respectively. The kind
means' complete-slate utility gain was +.2266 ([.0078, .4377]) across eight
boards, with actual point rate gain +.1406 ([−.0313, .3125]).

The best observed action beat raw by .1990 in utility and .1292 in actual
point rate across all slates. Choosing an action on two futures and scoring
it on the other two, then swapping the halves, narrowed those gaps to .0896
and .0396. That diagnostic has two futures per half and a shared checkpoint
deck. Rival public scoring differed on six of 56 pairs and rival wins on one.
There were 29 distinct BUY checkpoints with 17 Knights, four Year of Plenty,
four Monopoly, three VP and one Road Building draw. Four continuations had
a focal win and one a rival win. These outcomes give limited coverage of
purchase variants, opponent threats, and game wins.

## Reproduction

The frozen capture and scorer are at commit `9b989d5c`. The ignored
`runs/follow-up-wave/effects/` directory contains the source manifest,
per-board packet digests, public menus, off-slate audit, paired outcomes,
frozen kind means and score summaries. The focused corrected-simulator,
planner, proof and action-effects suite passed 100 tests. An exact repeat
reproduced all 28 board packets and five summary and manifest files
byte-for-byte. The saved public views reproduced every selected exact
root, and the paired dice matched through the common branch prefix.

```sh
PYTHONPATH=src /private/tmp/ctn-race-ssl/.venv/bin/python -m tools.race_action_disagreement_probe --workers 2 --out NEW_DIR
```
