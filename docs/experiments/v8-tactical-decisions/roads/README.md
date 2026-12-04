# Which road should take Longest Road?

**Keep the released road choice as the default.** The revised rule gained two wins on the original 96 boards and lost one on 64 independent boards. In all three reversed games, the branch that won still held Longest Road at the end, and neither branch ever built the settlement that justified changing direction. [Original-panel comparison](funding-shared-summary.json) · [Independent comparison](funding-independent-summary.json)

The question arises after v8 has already decided to buy a road that earns two points. Sometimes several legal edges take the same award, produce the same longest-trail length and cost exactly one wood and one brick. The decision still changes which settlements will be reachable later.

## First whole-game screen

Stock and the policy that protected every funding commitment won the same **35 of 96** fresh boards, including 21/48 against three peers and 14/48 against v8 and two specialists. The focal v8 player made 512 paid road purchases. The primary rule did not qualify for its 96-board reserve. [All primary assignments](screen-games.jsonl.gz) · [Paired results](screen-summary.json)

The one changed board was 811300095. At two points, seat 3 could take the award with roads 4, 18, 40 or 42. This is a second example where an award location mattered and the next named site was never actually built. [Complete stock census and intervention receipts](screen-games.jsonl.gz)

## Completed funding on 64 independent boards

Allowing a different last funding step produced **25/64 wins against 26/64 for stock**. One stock win became a loss and zero losses became wins. The paired difference was −1.56 percentage points with a seat- and field-stratified 95% interval of −4.69 to 0.00. The peer field went from 12/32 to 11/32. In the mixed field both won 14/32. The 96-board reserve stayed closed. [Independent comparison](funding-independent-summary.json) · [All choices and outcomes](funding-independent-games.jsonl.gz)

The 324 ordinary paid roads included 33 award acquisitions and 22 equal-award choices on 21 boards. Ten menus passed the revised guards, each reopening a completed funding action. Reranking the road also won on 86 but missed site 48. [Directions, sites and award survival](funding-independent-games.jsonl.gz)

The lost win occurred on peer board 811303062. Seat 3 had three points on turn 29. Both eventual focal totals included eight points from sources other than Longest Road. [Native title transfers, final actions and full game hashes](lost-award.json) · [Per-edge scoring projections](funding-independent-games.jsonl.gz)

## Revisiting the original 96 boards

On the same 96 physical boards as the first rule, the revised rule won **37/96 versus 35/96 for stock**. It gained two wins and surrendered zero. The paired difference was +2.08 percentage points (95% interval 0.00 to +5.21, one-sided sign test p = 0.25). The separate 64-board cohort above supplied the preregistered independent test. [Shared-board outcomes](funding-shared-summary.json) · [Original and revised moves](funding-shared-games.jsonl.gz)

Observing the exact public guards on these stock traces explains the difference in coverage. Of 37 menus with equally scoring roads, eight were outside the focal point band and four further menus had no settlement piece left. Exactly 24 more were protected solely by a completed funding commitment. Reopening them gave 25 eligible opportunities including the original one. [Observed guards for every stock menu](shared-guards.json) · [Passive observer](guards_in_games.py)

On 811300029, the new edge 33 aimed toward vertex 26. Both branches lost Longest Road on turn 78. Three won-or-lost games are too few to estimate which feature explains the advantage on new boards. [Both gained games and destinations](funding-shared-games.jsonl.gz) · [The independent surrendered win](lost-award.json)

## How the policies choose a direction

The experiment prices each named site whose distance falls by one when the new road is placed. It checks shortest legal paths of up to three paid roads, current production and ports, resource needs for all remaining roads and the settlement, and whether a rival can directly occupy or close the site. Thirty-two common dice sequences estimate whether the focal player can finance that route by its fifth own turn. A feasible site earns credit for the earliest settlement and city it can fund over twelve own turns. An edge must uniquely improve the best site's score by at least 0.5 point-turns. Each policy makes at most one different decision. Stock v8 chooses all subsequent roads, settlements and trades. [Price and original intervention](award_road.py) · [Preregistered experiment](PROTOCOL.md)

The first policy protects every purchase marked by the released funding planner. The motivating historical board revealed that this marker can remain active on the *last* step of a scoring plan. On the native historical menu, controlled price changes exercised these guards, including a tie among edges, a free road and a branch sacrificing a funded point. [Revised implementation](completed_funding.py) · [Independent follow-up protocol](COMPLETED-FUNDING.md) · [Guard checks](guard-checks.json)

The funding paths assume fixed robber placement, no forced discards or thefts, and no competing purchases before the settlement. They credit nominal income despite possible bank shortages. Excluding rivals who can settle directly leaves other forms of denial, including a rival reaching a nearby site with an additional road. A site's price describes an opportunity. The interventions spend just one road and provide no instruction to complete it.

## Human roads and their later settlements

The twelve archived four-player STAC league games contained 239 observed paid road actions. Twenty-one took Longest Road, including fifteen in nine games with at least one equal-length award-winning alternative. Stock often favored a different purchase, and the price order alone does not encode the human's actual purpose. [Per-decision prices, moves and observed sites](human-roads.json) · [Native source coverage](../../../../datasets/stac-decisions-v1/README.md)

In held-out game s1-league2-game2, seat 2 chose edge 67 over equally scoring edges 37 and 38 on turn 28. It was the only one of the three with a site that passed the funding and denial checks. Seat 2 settled that vertex, 50, on turn 40. In s2-league3-game5, another human chose edge 48 even though the price model favored edge 6, and later settled the site it associated with edge 48. These examples show both agreement about a reachable destination and disagreement about its relative value. The historical games only reveal the outcome of the edge actually played. [Human audit and board-level records](human_roads.py)

## The historical road on turn 36

On mixed board 811260029, stock had four points and selected road 34. Roads 29, 30, 34 and 64 each took Longest Road with a trail of five and raised the player's score to six. The other two edges shortened no site that met the thresholds. The rule chose 30 using only its view at turn 36. [Original decision](known-case.json) · [Funded alternatives and resource forecasts](funding-known-case.json)

The complete action hashes reproduced the earlier two native branches. After 30, ordinary v8 built settlement 24 on turn 56, closing the model's predicted site 25 itself, then settled vertex 26 on turn 60 and won on turn 72. The earlier projected route had named 26, while the current model purchases only the first edge. [Earlier native histories](../../v8-routes-to-ten/midgame/award-edge-case.json)

## Replaying the road under different future rolls

From the archived turn-36 position, four additional paired sets of dice and robber steals gave stock edge 34 one win and edge 30 two. Edge 34 never reached settlement 26. These are four repeats of each of two physical positions and are excluded from the fresh whole-game denominator. [All eight matched futures and subsequent settlements](forks.jsonl.gz)

From the first four independent changed roots, the revised policy won eight of sixteen new paired futures, exactly as many as stock. Four stock losses became wins and four wins became losses. The repeated outcomes share four positions and the original deck at each position. [Position-level reversals and acquisitions](fork-results.json) · [All sixteen native continuations](funding-forks.jsonl.gz)

## Reproduction

Use the frozen v8 gameplay sources from revision `262e7104` together with this experiment folder and the repository Python environment. The source check fingerprints tracked v8 gameplay, weights and arena dependencies. The future-roll comparisons use the same starting deck, changing only subsequent dice and robber-steal draws. [Primary registration](freeze.json) · [Revised registration](funding-freeze.json)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
lane=docs/experiments/v8-tactical-decisions/roads
.venv/bin/python "$lane/study.py" check
.venv/bin/python "$lane/study.py" replay
.venv/bin/python "$lane/funding_study.py" replay --stage independent
.venv/bin/python "$lane/funding_study.py" replay --stage shared
.venv/bin/python "$lane/human_roads.py" check
.venv/bin/python "$lane/guard_checks.py" check
.venv/bin/python "$lane/guards_in_games.py" check
.venv/bin/python "$lane/lost_award.py" check
.venv/bin/python "$lane/fork_results.py" check
```

The passive guard observer can regenerate the shared journal and its per-menu guard evidence together with `guards_in_games.py run --workers 3`. To regenerate the primary whole games use `study.py run --workers 3`, followed by `case` and `forks --workers 3`. For the revised rule run `funding_study.py case`, then its `run --stage independent --workers 3`, `run --stage shared --workers 3` and `forks --stage independent --workers 3` modes. Regenerate the position-level summaries with `fork_results.py run`. All player choices are experimental and available through the two policy classes in this directory.
