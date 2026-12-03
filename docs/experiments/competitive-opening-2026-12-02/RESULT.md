# What competitive openings teach the planner

Test first settlements together with their **return pick and first road**. Two human players chose a three-hex intersection, pointed toward two harbors, and eventually settled one. In both drafts, competing three-hex destinations disappeared during setup. Today's opening shortlist can omit the settlement that makes this plan possible. A useful test must also charge for the next road and settlement and check what the harbor actually buys. [Brazilian champion's annotated game](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my) · [Season 35 Division 1 replay](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N)

## Two human drafts

**2024 Brazilian national final.** Felipe Maranha took 9 wheat / 4 sheep / 10 wood in seat two. His two hoped-for return combinations disappeared. He took 6 ore / 3 sheep / 2 brick, which the recipe also chose on that return menu. On the first pick the planner ranked his site eighth or tenth out of 50 and left it off both four-site shortlists. The two rankings arise because the account identifies both of the first player's settlements and their roads but leaves their order ambiguous. Felipe's first road left two 3:1 ports available one more road away. Both remained legal through setup. His final board shows a settlement on the wheat-9 port. One inland triple was closed by his own return pick. [Account and diagrams](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my) · [Legal-menu reconstruction](brazil-2024-final-audit.json)

On the exact Brazilian board I forced either Felipe's first site or the planner's favorite, 5 wood / 8 ore / 11 brick. The planner chose the following roads, return pick and midgame in both arms. After the observed first-player prefix, three rotating hybrid opponents made their own decisions. Each prefix used 24 matched continuations. The earlier point build repeated in both cases. The wins changed direction with the possible draft history. [Protocol, game journals and exact-map checks](replay-fork/RESULT.md)

| Possible first player's site | New city or settlement by roll 32, Felipe / recipe | Wins, Felipe / recipe |
| --- | ---: | ---: |
| Site 25 | 18 / 9 | 9 / 7 |
| Site 42 | 15 / 5 | 7 / 8 |

**TwoSheep Season 35, Division 1.** The recipe scored all eight human settlements in its top four across their actual legal menus, picked one exactly and included six in its four-site shortlist. The road policy agreed on one of eight. NoisePond took 5 wheat / 8 wheat / 10 sheep first, covering 9 of the board's 16 wheat pips. The two targets along the planner's inland road were settled at picks three and five. Both coastal targets on NoisePond's chosen road survived. NoisePond ultimately took the 2:1 sheep port and finished on five points. Penarboy won. The exact pick sequence includes every player. [Public replay](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N) · [All eight choices and roads](d1/README.md)

**Seat four on that same board.** shaun95 took the 10 sheep / 8 ore harbor site first and the 11 wood / 5 wheat / 6 sheep site second. Both the human and the retained grant scorer favored this order. I replayed the entire human draft and swapped just those two placements with their attached roads. Both orders left the same eight buildings, eight roads and three opponents' starting hands. The human order gave wood, wheat and sheep. Reversing gave sheep and ore. [Replay](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N) · [Order protocol](d1-order/protocol.json)

| Same site pair, 24 matched futures | Human order | Reversed order |
| --- | ---: | ---: |
| Wins | 3 | 4 |
| New city or settlement by roll 32 | 9 | 8 |
| Mean rolls to first build or development card, capped at 32 | 9.83 | 7.83 |

There were three wins gained and four lost by using the human order, so the two rows' similar totals hide seven different winners for the focal seat. Across an earlier independent 32-board hard-pool panel, reordering the recipe pair also tied recipe at 12 wins apiece and advanced the first spend from 5.63 to 4.75 rolls. Keep evaluating both orders of the same physical pair in seat four. The cards' purchasing power depends on what the pair already produces. [This board's paired results](d1-order/evaluation/summary.json)

## Would the coastal road work if only the road changed?

I forced each human's first settlement, then forked the first road toward the human's ports or along the ordinary planner's road. All subsequent moves were free choices by the same policies in both arms. Each of the three starting positions used three hard-pool opponent rotations and four paired chance tapes. The two Brazilian positions are alternative histories of one board. The Division 1 fork begins after NoisePond's first settlement. Its later setup therefore differs from the fixed-draft seat-four order experiment above. [Road protocol](port-fork/protocol.json) · [Human vs. ordinary road results](port-fork/evaluation/summary.json)

| Starting position, 12 pairs each | Settled a target port, human / ordinary road | Used its discount, human / ordinary road | Wins, human / ordinary road |
| --- | ---: | ---: | ---: |
| Brazil, Caio first at 25 | 10 / 3 | 8 / 2 | 7 / 3 |
| Brazil, Caio first at 42 | 7 / 4 | 7 / 4 | 2 / 2 |
| Division 1, NoisePond | 11 / 2 | 8 / 2 | 5 / 6 |

Discount use counts an actual maritime trade for which the targeted harbor supplied the price and no other owned harbor supported that price. In each scenario the coastal road increased both acquisition and use. The D1 fork gained nine acquisitions and lost one net win. A coastal option earns its place in the opening evaluation when we can quantify what the later exchange funds and what the player gives up to get it.

## Fresh test of seat-three denial

Seat three picks immediately before seat four gets both settlements. Within two points of its own best recipe score, the challenger chose a site that reduced the best ore-and-wheat pair left to seat four. The threshold was at least a third of a city recipe per 36 rolls, using the lower of expected ore divided by three and wheat divided by two. This is a production upper bound before rolls, the robber or trades. All other focal moves used the same policy. [Frozen protocol](protocol.json) · [Scoring rule](denial.py)

Of 192 fresh boards, 24 changed. Each changed board received three paired chance tapes, totaling 144 completed games. The other 168 had identical policies throughout and exactly zero paired difference. For the 24 changed boards, fourth seat's realized ore–wheat production fell on 14, tied on six and rose on four. It built a city by roll 32 in 22/72 continuations versus 32/72 with ordinary recipe. Seat three also improved its own city-resource production on 17 boards, so these comparisons include both effects. [Fresh results](pilot/summary.json) · [Independent verification](panel-verification.json)

| Seat-three outcome | Recipe | Denial |
| --- | ---: | ---: |
| Wins on changed boards | 24/72 | 28/72 |
| First new city or settlement by roll 32 | 44/72 | 42/72 |
| Mean rolls to that first point, capped at 32 | 23.94 | 23.47 |

The challenger gained 14 wins and lost 10. Its estimated difference was **+5.56 percentage points on changed boards** (95% whole-board interval −11.11 to +20.83) and **+0.69 points over all 192 seat-three boards** (−1.22 to +2.78). The first-pick scorer, including the shared shortlist, took 128 ms median and 393 ms at the 95th percentile with six workers. On the first changed board, 198760005, seat three switched from vertex 22 to 13 at a cost of 0.30 recipe points. Seat four lost all direct city-producing capacity from its pair and seat three still lost on all three tapes in both arms. Leave denial experimental. [Case 198760005](pilot/cases/198760005.json)

## What to test next

1. **Which first settlements buy a usable fallback?** Give the current four-site shortlist one additional candidate. Score each legal first settlement with each legal road direction, then draft the return pick with the existing seat-aware opponent model. For each completed draft, ask whether at least one third site on that same road survives, whether the hand and production can pay the extra road and settlement, and how soon the resulting port can exchange the pair's surplus for a missing build ingredient. A 2:1 sheep port has different value to a pair that already produces sheep than to one that must acquire it. Compare a fifth candidate based on next-best recipe score, the funded fallback candidate, and the same fallback scorer limited to the original four. That separates missing choices from a bad ranking. Report first port acquired and used, first two point builds, scoring time and full-game wins. The two human cases should be fixtures for this test.
2. **What if the two best returns both disappear?** Compare first picks on the worst quarter of legal simulated returns as well as their mean. Preserve a city or development-card route and a road-and-settlement route where the board permits both. Include denial by the player's own return when evaluating the road. The earlier calibrated site-survival model changed only one of 32 decisions and tied recipe 10–10. A new rule should identify first picks where the insurance changes the selected site or road. [Prior forecast and case](../seat-aware-opening/RESULT.md)
3. **Which human patterns transfer?** Label all eight decisions and their legal alternatives before viewing the winner. Split by entire tournament or league season, with all picks from each board together. On held-out games report full-menu rank, shortlist coverage and road destination survival. Run disagreements on matched simulator futures and separately report fresh-board wins. As a second evaluation condition, enable the same domestic-trading policy in both arms. The Brazilian final included negotiated assistance and robber pressure. This simulator panel used maritime trades only. [Champion's account](https://catanvanguard.substack.com/p/i-did-it-again-the-journey-to-my) · [Public replay catalog](https://twosheep.io/games?to=Champs-Season35-Div1)

For a first pilot of the fallback intervention, freeze 32 new boards, rotate the focal player through all four seats, and hold the retained seat-four ordering common wherever its fixed-pair premise applies. Use the same board, seat, hard lineup, dice, steals and initial deck for all arms. Report all assignments and changed decisions separately. Reserve the next disjoint board block before choosing weights. Use a positive whole-board win interval on an independent confirmation before promotion. On five published U.S. Nationals maps only 38/128 fresh simulator boards matched both their wheat and ore ranges. The D1 board was unusually brick-poor. Report both an ordinary random-board panel and a separately frozen panel stratified by resource supply. TwoSheep's own 108-game study motivates board-relative wheat and brick as covariates. A larger human corpus can test whether their relationship survives different events and trading rules. [Official map audit](map-audit/README.md) · [TwoSheep's league analysis](https://blog.twosheep.io/2024/03/data-driven-insights-strategies-of.html)

## Reproduction

The common decision policies come from planner revision `4a066a39`. The experiment checkout `fef08958` adds the earlier opening forecast and study hooks. The engine manifest pins corrected Catanatron `ecf931181b9a65bb4116a2153fb78c16f1438e00`. The hard pool rotates a heuristic, ore–wheat–sheep specialist and port specialist. Each policy sees its own legal player observation. The experiment harness sets exogenous chance and validates final states. There is one independent board for each human case. More tapes on those boards measure sensitivity to luck and opponent assignment.

See [reproduction commands](REPRODUCE.md) and the [fresh-board manifest](pilot/manifest.json).
