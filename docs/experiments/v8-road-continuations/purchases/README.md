# Spending one hand on a city, an exact settlement or Longest Road

V8's funding planner can commit to a bank exchange before its destination planner compares the settlement it would forgo. The experimental player prices the alternatives at that first payment. It projects leftover cards, resulting income, follow-up purchases and whether a rival could take its Longest Road with one more road. It can spend on the competing route during this turn, then returns control to the released player. [Experimental player](chooser.py) · [Registered rule and comparison](PROTOCOL.md)

## Fresh full games

**Keep the released purchase policy.** Both players faced the same 48 boards. Stock won 14 and the chooser won 11. Three games changed and all three lost a stock win. The win-rate difference was −6.25 percentage points, with a paired 95% interval of −12.50 to 0.00 and a one-sided sign test of 1.00 for improvement. Against three peers, stock won 7/24 and the chooser 6/24. At specialist tables those counts were 7/24 and 5/24. The 64-board reserve stayed closed. [Matched outcomes and confidence intervals](screen-summary.json) · [Game-by-game evidence](screen-games.jsonl.gz)

The player saw 339 paid menus through its first switch or the end of the game. Twelve protected winning lines took precedence. There were 23 menus on 17 physical boards where competing route families were available. Three compared a city with a one-road settlement, three compared a city with an award road and one compared an already connected settlement, a one-road settlement and an award road. Every fresh menu offered a subset of city, one-road settlement and award-road choices. One comparison included a road to a destination already in memory. The chooser successfully completed every step in all three changed routes. [Coverage and switched route families](opportunities.json)

| Fresh board | Stock purchase | Actual changed purchase | Final focal points, stock / chooser |
| --- | --- | --- | ---: |
| 811352001, mixed | Settle 47 on turn 54 | Pay two wheat for one brick, build road 62, settle 45 | 11 / 9 |
| 811352004, peers | Settle 30 on turn 44 | Pay three brick for ore, upgrade city 10 | 10 / 9 |
| 811352005, mixed | Settle 23 on turn 52 | Build road 3 and take Longest Road | 10 / 8 |

All three interventions replaced a connected settlement. On 811352005, the award took the player to six points immediately while settling would leave it at five. The challenger still lost 26 turns earlier than stock finished its winning game. The player had assigned zero immediate one-road exposure following that award. This estimate considered the rival's current road geometry and resource count. [Same-hand prices, alternatives and outcomes](screen-games.jsonl.gz)

The native continuations distinguish three different losses. On 811352001 the alternative really did reach eight while stock remained at six through turn 62. It lost the title to seat 1 on 63. Stock later took the same title on turn 86 with road 17 and won immediately. On 811352004 the forecast ended the city turn at six points with two wood and two brick left. The native player spent them on roads 39 and 40, took the title at eight, and lost it one turn later. The projection only offered a single road that could capture the award on its own. Stock settled 30, bought the same city four turns later and won on a development purchase. It built settlement 41 on 52, eight turns earlier than city-first.

On 811352005, **the player held Longest Road to the end in both games**. Stock settled 23 on 52 and took the award on 60. The other sequence took the award on 52 and settled 23 on 60. Both had seven at the end of turn 60 and eventually built settlement 10 on 68. The stock branch won on 96. A rival purchased a development card and won on 70 in the alternative. The subsequent purchase histories still differed after both branches held the same site and award. The forecast omits rivals' ordinary spending and routine development purchases. [Native score checkpoints, award transfers and full purchase histories](switch-delivery.json) · [Reproduction](switch_delivery.py)

On 811352005 the first eleven recorded opponent decisions after turn 52 matched, ignoring version and trade IDs. Seat 1 then offered wheat to seat 0 for ore in the stock game, or brick to seat 2 for ore after the early award. Both offers were rejected. The first differing opponent action that moved resources came on turn 57. In the stock game seat 1 accepted a domestic trade. In the other game seat 3 exchanged three wheat for a brick at the bank.

The rival that won, seat 0, actually drew the **same 22nd development card from the same deck on turn 70** in both games. It was a victory point. Seat 0 had built a city on turn 54 and claimed Largest Army with a Knight on turn 62 in both. The extra point came from card 15 of the deck. With the early award, seat 0 purchased that victory point on turn 58. With stock, seat 3 purchased it on turn 61. Consequently card 22 took seat 0 from nine to ten after the early award and from eight to nine with stock. The replays establish the order of transactions and scoring. Attributing the changed purchase order to a particular earlier trade would require a separate intervention at that trade. [Rival decisions, both purchase ledgers and terminal draws](rival-reply.json) · [Native checker](rival_reply.py)

The first two changed roots had three further chance sequences each. On all six, both the ordinary purchase and the intervention lost. Two of the city-10 continuations changed which opponent won. These continuations use two underlying decision positions. The original stock wins at those positions were sensitive to later rolls and steals. [Frozen alternate futures](forks-games.jsonl.gz)

## The city on turn 58

At six points on 811303033, seat 0 held two wood, four brick, one sheep, one wheat and three ore. Earlier it had built road 60 toward settlement 48. It could afford the final road 65 and settlement 48 immediately. It could also trade four brick for wheat and upgrade settlement 19 to a city, or settle directly at 52. All three routes delivered the same seventh point. [Native history and competing local moves](../../v8-tactical-decisions/followthrough/city-or-site.json)

| Affordable route from that hand | Cards left after spending, wood/brick/sheep/wheat/ore | Mean points after one / two more own turns | Expected cards per roll after purchase | Decision value |
| --- | --- | --- | ---: | ---: |
| Trade four brick for wheat, build city 19 | 2/0/1/0/0 | 7.42 / 7.83 | 1.389 | 8.243 |
| Build road 65, settle 48 | 0/2/0/0/3 | 7.58 / 7.92 | 1.139 | 8.185 |
| Settle 52 | 1/3/0/0/3 | 7.42 / 7.67 | 1.250 | 8.092 |

The model forecast a faster next point from site 48. The city's higher production outweighed that advantage. The player kept city 19 and reproduced the complete turn-86 win. Forcing site 48 had previously lost that original game with nine points. Either route won once on two additional dice and steal sequences. This case was public before registration and demonstrates the intended comparison. [All route forecasts, scores and original end states](anchor.json)

The first two follow-up turns show how those forecasts differed from the native player. On the original tape, both branches settled 52 on turn 62 and ended at eight points. On turn 66 city-first settled 45 and reached nine. Site-first built roads 67 and 66 and remained at eight. On the first alternate tape, city-first stayed at seven on both turns while site-first reached eight on turn 62. On the second alternate tape city-first reached eight one turn sooner and both ended the second follow-up turn at eight. All six complete histories reproduced their previously registered end states. [Native purchases and end-of-turn scores on all three tapes](anchor-delivery.json)

## Evaluation and reproduction

The 48 screen assignments balance the focal seat across four positions at peer and specialist tables. Both branches use the same original deck, dice and steal draws and play through a native winner. Verify the decision's first action and all subsequent required payments against the native event stream. Count at most one changed route per game. A same-turn finish overrides the experiment, and a later unavailable action cancels the remaining route. The passive baseline checks both fields against the ordinary v8 trace. [Board assignments and exact player source](freeze.json) · [Evaluator](experiment.py)

The first evaluator stopped when it compared a maritime trade recorded with native tuples against its JSON list representation. The checker stopped before writing its first panel summary or game journal. The corrected evaluator normalizes the two trade vectors before testing equality. The two registrations have identical player source hashes, protocols and schedules. [Original registration](freeze-initial.json) · [Exact checker correction and hashes](runner-repair.json)

Use the pinned checkout described in the parent report. From its root, with the project Python environment active, `PYTHONPATH=src:. python docs/experiments/v8-road-continuations/purchases/experiment.py check` validates the screen journal. Replace `check` with `replay` to replay one full game in each field, or `anchor` to reproduce the city decision. The `run --workers 2` command regenerates the complete screen, and `forks --workers 2` regenerates the registered alternate futures. `anchor_delivery.py check` reproduces the realized points in both investment branches on the original recorded chance and the two archived alternate sequences.

Use `switch_delivery.py check` to verify stock and the alternative on every changed screen board. Use `opportunities.py check` to reproduce the menu counts from the saved screen and alternate histories.
