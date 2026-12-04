# Does dynamic trading win more four-player games?

**Yes, on the registered mix of opponents.** The dynamic player won **186 of 512** matched boards (36.33%). Released V9 won **160 of 512** (31.25%). That is **26 additional wins**, or **+5.08 percentage points**. The paired 95% interval was **+0.39 to +9.77 points**. Changing the focal player turned 92 losses into wins and 66 wins into losses. The exact two-sided test on those discordant boards gave *p* = 0.0464. All 1,792 games, including the feature comparisons, reached an official winner. [Primary results](results.json) · [Game records](games.jsonl.gz) · [Independent verification](diagnostics.json)

The gain depended on the opponents. Nineteen of the 26 additional wins came against tournament-trained players. Against three released V9 players the change was one win. Against three dynamic opponents the focal player lost three wins. These results describe the frozen classic V9 planner with the original dynamic price rule. Its current simulator preset is `v9-dynamic-control` (also `v9-direct-price`), and its desktop flags are `--v9-dynamic-control` and `--dynamic-v1`. The current default combines the dynamic market and direct pricing with a robber forecast and neural economic planner. [Play in the simulator](../dynamic-trading/PLAY.md) · [Play in JSettlers](../../../integrations/jsettlers/README.md)

![Paired win-rate differences and 95% intervals for the registered comparison and three trading restrictions](win-rates.png)

## Where the wins came from

| Other three players | Boards | Released V9 wins | Dynamic wins | Difference in percentage points (paired 95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Released V9 | 128 | 43 | 44 | +0.78 (−8.59 to +10.16) |
| Dynamic V9 | 128 | 30 | 27 | −2.34 (−10.94 to +6.25) |
| Tournament-trained | 128 | 49 | 68 | +14.84 (+5.47 to +24.22) |
| Mixed V9 and two V8 players | 128 | 38 | 47 | +7.03 (−2.34 to +17.19) |

Under first-accept rules, the focal player went from 87 to 97 wins on 256 boards, a change of +3.91 points (95% interval −3.13 to +10.55). Under proposer-choice rules, it went from 73 to 89 wins on the other 256 boards, a change of +6.25 points (0.00 to +12.50). These field and settlement splits are exploratory. [Field and settlement results](results.json)

## What the extra trading bought

| Focal player, per game | Released V9 | Dynamic V9 |
| --- | ---: | ---: |
| Offers submitted | 12.58 | 24.57 |
| Deals completed as proposer | 6.05 | 9.02 |
| Deals completed as recipient | 4.39 | 3.86 |
| Outgoing deals that made a new purchase kind legal | 2.47 | 5.19 |
| Purchases as the next ordinary move after an outgoing deal | 2.55 | 4.20 |
| Development cards bought | 4.60 | 5.11 |
| Bank or port exchanges | 3.58 | 3.00 |
| Final victory points | 7.61 | 7.92 |

The dynamic player submitted 6,616 second or third offers and completed 1,729 of them. It closed **multiple deals on 744 of its turns**, traded with **different partners on 503**, and closed **three deals on 96**. It also accepted two or more separate deals on 36 opponent turns. Released V9 did that on 35 opponent turns when other players could send repeated offers. [Turn and recipient counts](diagnostics.json)

The dynamic player sent 4,417 offers to exactly two opponents and 1,273 to all three. Across the 512 games, 2,041 of its offers asked for two cards and 355 of those settled. Under proposer-choice rules, 593 offers attracted multiple willing sellers. On 322 of those offers the proposer chose a seller other than the first one who agreed. [Audiences, prices and replies](diagnostics.json)

On turn 58 of board 497620000, the focal player bought wood for one sheep from seat 1. Seat 2 refused one ore for brick. The player raised its offer to two ore, seat 2 accepted, and both a road and a settlement became legal. This records exactly what the second trade unlocked. Across the panel, most of the extra purchases were development cards. Average cities built changed by +0.03 per game, with a paired 95% interval of −0.07 to +0.13. [Board and turn receipt](diagnostics.json) · [Purchases](results.json)

The dynamic player sent more offers and completed a lower fraction of them (36.7% versus 48.1%). It also spent more total time considering offers. Proposal decisions averaged 27.0 ms for dynamic V9 and 30.3 ms for released V9. With 23,611 and 10,203 calls respectively, that comes to about 1.25 versus 0.60 seconds per focal game. These wall-clock measurements include contention between concurrent workers. [Timing and counts](results.json)

## Which features helped?

On the 256 boards against released V9 and tournament-trained opponents, the full dynamic policy won 112 games. Each row changes one feature and compares the resulting player with that same full-policy control.

| Restriction | Restricted wins | Full wins | Full minus restricted, percentage points (paired 95% interval) |
| --- | ---: | ---: | ---: |
| Deliver the offer only to the first-ranked invitee | 102 | 112 | +3.91 (−1.56 to +9.38) |
| Allow one submission per turn | 94 | 112 | **+7.03 (+1.17 to +12.89)** |
| Allow requests for only one card | 104 | 112 | +3.13 (−1.95 to +8.20) |

Repeated offers showed the clearest win signal. With the full budget, the player gained 40 wins and lost 22 relative to the one-submission version (*p* = 0.0300). Wider invitations produced 365 additional completed deals on these boards while using 755 fewer offers. Allowing two-card requests produced 166 fewer deals yet gave the player slightly more exchanges that unlocked a purchase. Neither the audience-size comparison nor the basket-size comparison resolved the direction of its win-rate effect. All three comparisons are exploratory and share controls. Their quoted intervals are individual 95% intervals, and none of the three exact tests clears a Holm correction at 5%. [Feature results](restrictions.json) · [Feature game records](restriction-games.jsonl.gz)

## What the player can do

The player starts with a purchase it can make on the board and checks which cards are missing. It can pay up to two spare cards for one or two missing cards. It compares candidates with buying through a port or holding its hand. It estimates what each possible seller could gain using public inventory bounds and selects one, two, or three invitees. If it needs a second exchange, it discounts that opportunity for the possibility that no seller will cooperate. A proven winning line takes precedence. [Policy and price selection](../../../src/colonist_rl/dynamic_trade_policy.py)

Each recipient sees the offered price and its own legal responses. In first-accept play, one willing player fills the offer. In proposer-choice play, the proposer can choose among willing players. An exchange changes both hands atomically. After refusals, a purchase, a bank trade, or a settlement, the turn owner can evaluate another price. All submitted quotes, including rejected ones, count toward its budget of three. A recipient can accept a second, separately posted offer in the same opponent turn if it can still pay. An already-refused price becomes eligible for that seat again only if the relevant position changes. [Market and turn ledger](../../../src/colonist_rl/dynamic_market.py)

## What happened in desktop Practice

On turn 56 of an offline game, seat 0 bought wheat for brick from seat 1, built a road, bought brick for wood from seat 3, then built a settlement. The four players made 105 offers. They addressed 46 to two opponents and 12 to the whole table. The server settled 28 exchanges, with two deals on four different turns. All four V9 workers played through the official finish. The server replay provides a separate check of the desktop adapter. [Native results and public replay](native/README.md)

## How the comparison works

The primary comparison uses a pair of games on each of 512 physical boards. One focal seat changes its outgoing trading policy. On each board the two games share its seat, the other three players, starting board, development deck, turn-indexed dice, and steals keyed by turn and ordinal. The four possible opponent lineups and two settlement rules have equal weight. Every player uses its own observation. The stock and dynamic focal players both call the released V9 for ordinary moves and incoming offers. The frozen stock runner reproduced an archived game's entire action sequence and terminal scores. [Primary protocol](PROTOCOL.md) · [Control parity and scorer checks](checks.json)

Three further comparisons each restrict one feature on the same 256 boards against released V9 or tournament-trained opponents. They use the full dynamic focal player on those boards as a shared control. For the single-recipient comparison, the policy still chooses its price with potential backup sellers in mind, then delivers it only to the first-ranked seller. [Feature comparisons](ABLATIONS.md)

The simulator records dynamic refusals in the market journal and in the proposer's turn history. A rejected stock offer also advances the native simulator by two state versions and appears in the ordinary public action history. A rejected dynamic invitation consumes one submission and zero native versions. All completed exchanges use the native settlement. First-accept play in the simulator shuffles reply order independently of willingness. JSettlers uses actual server arrival order and timeouts. Tournament-trained opponents are simulated policies. [Runner](arena.py) · [Reproduction commands](REPRODUCE.md)

The optional counteroffer API lets an invited player quote a different price to the turn owner. These games exercised the autonomous outbound policy and the ordinary V9 response policy. The counteroffer API has separate protocol tests. [Counteroffer examples](../dynamic-trading/COUNTEROFFERS.md)
