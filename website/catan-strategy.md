(beginner-strategy)=
# From the first settlement to the tenth point

A road can reach the right intersection and still cost you the settlement if it spends your last wood. This guide for intermediate players works through that decision and eight others using V13 games and human championship play.

[Opening draft](#draft-a-route-to-your-third-point) · [Settlement races](#fund-the-settlement-before-racing-the-road) · [Robber](#choose-the-robber-hex-before-choosing-the-victim) · [Trading](#reprice-your-surplus-when-the-table-shifts-from-settlements-to-cities) · [Midgame](#in-midgame-choose-the-purchase-that-funds-the-point-after-it) · [Endgame](#near-ten-count-the-whole-winning-turn-before-taking-an-award)

(what-should-your-first-two-settlements-do)=
## Draft a route to your third point

Before you place the first road, name the intersection you want for your third settlement. If the road cannot reach a worthwhile site in time, look for a pair of starting settlements that can finance a city on one of them.

```{figure} strategy-figures/purchases.svg
:alt: Road then settlement led V13’s opening purchases. City then development card was the second most common pair.

Road into settlement was V13’s most frequent opening. A city was common enough to plan for from the draft. The curves show when each route delivered a scoring build. [Purchase sequences and timing](strategy-methods.md#purchase-data)
```

**Walkthrough**

Suppose your first site produces ore and wheat. One return pick adds wood and brick, but even after your free setup road the nearest good intersection is two roads away. Getting that point will cost **three wood, three brick, one sheep and one wheat**. You also need the intersection to stay open. If your other pick adds wheat on a different number and gives you a strong site to upgrade, price the city route before committing to expansion. Shorten the first route to an immediately reachable wheat port and the choice can swing back.

```{container} strategy-evidence
**Research evidence**

Road then settlement opened 315 of 752 V13 games. By personal turn four, V13 had built an extra settlement in 342 games and a city in 247. Those are opening frequencies across the entire field, including losses. [Draft strength by seat](strategy-methods.md#draft-data) · [Purchase counts](strategy-methods.md#purchase-data)
```

(what-can-first-and-fourth-seat-do-with-the-starting-hand)=
## In first seat, use an immediate purchase to break a close last pick

On the eighth placement, lay out the grant from each finalist. If two sites offer comparable production, favor the hand that pays for a useful move before anyone else rolls. Give up a stronger number only when you can name what moving first secures.

```{figure} strategy-figures/first.svg
:alt: The first-turn tactic produced 19 purchases in 64 games versus 11 with ordinary V13. Starting cards alone covered 17 versus six.

The extra purchases came from the starting hand. In both groups, every first-turn purchase was affordable by the end of the roll. [First-turn funding](strategy-methods.md#first-data)
```

**Walkthrough**

On one matched board, the ordinary return site had eight production dots and granted brick, sheep and ore. V13 bought nothing on turn one. The alternative had five dots and granted wood and brick. V13 immediately built a road. Choosing the road-ready site gave up three production dots, an expected three fewer cards per 36 rolls before upgrades or blocks. At your table, trace the road. Does it put you on a contested intersection or open a port before a rival can cut you off? If the route will stay open and its endpoint only duplicates a resource you already produce, keep the eight-dot site.

```{container} strategy-evidence
**Research evidence**

The tactic raised first-turn buying by 12.5 percentage points on 64 matched boards (95% interval +1.6 to +23.4). Both openings reached a new settlement or city by turn four on 42 boards each. The alternative won 22 games and ordinary V13 won 23. [Matched outcomes and intervals](strategy-methods.md#paired-data) · [Walkthrough board](strategy-methods.md#walkthrough-positions)
```

## In fourth seat, place the site that pays for your next move second

Set both settlements and their roads in your mind before placing either. Compare the two grants. Take wood and brick second when a road would give you access to a site you want. If a city is your next purchase, do the same arithmetic with ore and wheat.

```{figure} strategy-figures/paired.svg
:alt: The lower panel shows that reversing fourth seat’s fixed pair increased road-ready grants. The change in scoring builds by turn four was zero.

Read the lower panel for fourth seat. Swapping the order produced more road-ready hands. The additional road materials bought no overall increase in scoring builds by turn four. [Paired opening results](strategy-methods.md#paired-data)
```

**Walkthrough**

The championship board below offers the same two sites in either order. Place A second and collect three wheat. Place B second and collect wood, brick and sheep. The player chose B, built a road on their first turn, and still produced from the three wheat hexes at A. The cost of that road-ready hand was the wheat they could have held at setup.

```{figure} strategy-figures/opening-board.svg
:alt: Two maps show the same sites and roads. Placing the three-wheat site second grants three wheat. Placing the other site second grants wood, brick and sheep.

The green marker moves with the second pick. The roads and future production stay the same. [Starting hands](strategy-methods.md#opening-board-data) · [Original replay](https://twosheep.io/replay/-Nrm7BoVvcNpjphoWSgU)
```

```{container} strategy-evidence
**Research evidence**

Championship players took the wood-and-brick hand on 50 of 52 boards where only one order offered it. In V13’s matched test, the swap changed eight starts and raised road-ready grants from 18 to 26 of 64. Both versions reached a scoring build by turn four in 48 games. [Human draft counts](strategy-methods.md#opening-board-data) · [Bot outcomes](strategy-methods.md#paired-data)
```

(when-is-a-settlement-worth-racing-for)=
## Fund the settlement before racing the road

When a rival can settle on your target or next door, count the cards for the road **and** the settlement. If you can finish both this turn, claim the site before a discretionary purchase. If you can only build the road, inspect the rival’s legal placements before committing your last wood.

```{figure} strategy-figures/race.svg
:alt: Two of five directly threatened sites closed before V13’s next roll. All 60 observed sites where the rival needed one road stayed open.

One rival claimed the target itself. Another settled next door. Either move erased the value of waiting to settle there. [Claims and closures](strategy-methods.md#race-data)
```

**Walkthrough**

On its fifth turn in a recorded game, fourth seat held one wood, two brick, one sheep and two wheat. It spent the wood and a brick to extend its road. The new endpoint was legal, but the remaining hand was one wood short of a settlement. The very next player built on a neighboring intersection and closed the endpoint. Before spending in that position, try to secure the second wood or identify another site the road would still serve.

```{container} strategy-evidence
**Research evidence**

Across 64 recorded games, two of five directly threatened opportunities closed before V13 rolled again. None of the 60 observed opportunities where a rival needed one more road closed in that window. Five direct threats support checking the map, but give an imprecise estimate of the risk at another table. [Opportunity counts](strategy-methods.md#race-data) · [Walkthrough position](strategy-methods.md#walkthrough-positions)
```

(where-should-the-robber-go)=
## Choose the robber hex before choosing the victim

Compare the production you would shut down on two legal hexes, including your own. Then choose which adjacent opponent can least afford to lose a random card. A rival one purchase from ten can justify blocking a weaker number.

```{figure} strategy-figures/robber-board.svg
:alt: Hex A, a 6 brick, would block 15 rival cards per 36 rolls. Hex B would block 12. Both spare V13’s production.

Both marked hexes let V13 steal from the same five-point leader. The 6 brick blocked more rival production at the same cost to V13. [Legal hexes and production](strategy-methods.md#robber-board-data)
```

**Walkthrough**

Three units of rival production touched the 6 brick. Five of 36 dice combinations produce a six, so parking the robber there would deny 15 cards per 36 rolls. The other marked hex denied 12, and neither touched a V13 building. V13 chose the brick and robbed the leader. Before making the same move, check who needs brick. A leader who can finish with ore and wheat may give you a better target elsewhere. The block lasts only until the robber moves.

```{container} strategy-evidence
**Research evidence**

When both a sole public leader and a lower-scoring rival could be robbed somewhere on the board, V13 stole from the leader 70 times in 109 decisions. The remaining 39 show how often a score-only rule would choose differently. [Victim-choice graph and counts](strategy-methods.md#robber-data)
```

(what-does-one-card-cost)=
## Reprice your surplus when the table shifts from settlements to cities

Before quoting brick, look for a rival still building roads. Before selling wheat, count what your next upgrade needs. Use the stage of the game to find a likely trading partner, then set your price from the board in front of you.

```{figure} strategy-figures/price.svg
:alt: Five resource-price curves show brick falling toward one-for-one in both cohorts while wheat held its price at the championship tables.

Brick got cheaper between rounds 1–5 and 11–15 in both populations. Championship wheat stayed near 1.25 cards paid per wheat. Each dot is an average of completed deals. [Prices and sample sizes](strategy-methods.md#price-data)
```

**Walkthrough**

Suppose it is round 12. You hold three ore, a wheat and two brick. One more wheat buys a city. Look for a wheat producer with an unfinished road and offer a brick. Before sweetening the bid, trace the road your payment could fund. If it races you to a port, ask a different seller. A player saving wheat for their own upgrade has little reason to accept even if the table traded one-for-one earlier.

```{container} strategy-evidence
**Research evidence**

Championship buyers paid 1.25 cards per brick early and 0.98 in rounds 11–15. V13 paid 1.28 and 1.02 in the same windows. Availability also mattered. In rounds 11–15, V13 secured ore on 13 of 37 requests and wheat on 18 of 25. Late prices describe the games still running. [Completed prices](strategy-methods.md#price-data) · [Offer-success graph](strategy-methods.md#fill-data)
```

(when-is-a-port-better-than-a-player-trade)=
## Reserve the build cards before choosing between a player, port or bank

Set aside everything you already hold for the intended purchase. Compare what each exchange leaves in hand and what a player could do with your payment. Pay 4:1 when it completes a time-sensitive build and the cheaper offer would hand a rival the stronger turn.

```{figure} strategy-figures/trade.svg
:alt: Two sheep to a player or four sheep to the bank left a city affordable. Two wheat to the matching port left the hand short two wheat.

Two exchanges cost two cards apiece. Only the sheep payment left the city funded. [Costs and remaining hands](strategy-methods.md#trade-data)
```

**Walkthrough**

V13 held **four sheep, two wheat and two ore**. It needed one ore. A player would take two sheep. The wheat port wanted both wheat. Paying the player upgraded the city immediately and left two sheep. Using the port meant finding two wheat all over again. The bank would take four sheep and still leave the city affordable. A generic port would take three sheep if you owned one. On this board V13 had only the wheat port.

Now change one detail. Suppose the seller is at nine points with a connected settlement site, and the rolls and trades you have seen suggest sheep is the one card they lack. Paying the bank keeps the city and withholds that opportunity. If the city can safely wait, keeping the four sheep leaves another option next turn.

```{container} strategy-evidence
**Research evidence**

The player deal and city were observed in one game. The port, bank and waiting lines are hand calculations. In rounds 1–5, players supplied 195 of V13’s 227 completed exchanges on its own turns. [Exchange channels by port access](strategy-methods.md#channel-data) · [Recorded hand](strategy-methods.md#trade-data)
```

(how-does-the-plan-change-near-ten-points)=
## In midgame, choose the purchase that funds the point after it

When several builds are affordable, compare what each adds to your next two turns. A city repeats the output of a known site. A settlement can add a missing number, resource or port. A development card earns its place when its possible draws advance a specific plan or defend a position worth keeping.

```{figure} strategy-figures/spend.svg
:alt: Development cards made up 45 percent of V13 purchases at four or five visible points. Roads made up 46 percent at six or seven.

V13’s spending shifted with its score. Use the alternatives in each band to question your default purchase. [Purchase mix by visible score](strategy-methods.md#spend-data)
```

**Walkthrough**

At five visible points, one V13 hand held one wood, one brick, one sheep, two wheat and three ore. It could pay for a settlement, a city or a development card. V13 upgraded the site on **6 brick, 5 wood and 11 sheep**. That upgrade adds an expected five brick, four wood and two sheep per 36 unblocked rolls. It also left a road in hand. A settlement would have earned the same immediate point. To favor it here, look for a new site whose port, missing resource or exposure to a rival is worth more than that extra production.

```{container} strategy-evidence
**Research evidence**

Development cards accounted for 122 of 274 purchases at four or five visible points, including purchases by eventual losers. The city position comes from a single recorded game. The win rates for its unplayed alternatives are unknown. [Purchase counts](strategy-methods.md#spend-data) · [Walkthrough positions](strategy-methods.md#walkthrough-positions)
```

## Near ten, count the whole winning turn before taking an award

Count your hidden points, then lay out the roads, trades and scoring builds you can complete this turn. If the sequence needs someone to accept a trade, check a port or bank backup. Taking Longest Road is especially valuable when you can spend its two points before a rival gets a turn to take them back.

```{figure} strategy-figures/finish.svg
:alt: Longest Road changed hands in 56 percent of games where it was awarded. Largest Army changed hands in 18 percent.

Longest Road changed holders in 413 of 744 games where someone claimed it. A scoring line that ends the game immediately avoids that risk. [Awards and winning actions](strategy-methods.md#finish-data)
```

**Walkthrough**

V13 started its thirteenth turn at seven points. After rolling, it held six wood, four brick and six ore. Put aside **one wood and one brick for the final settlement**. Three roads now fit the budget. The third reached an open site and took Longest Road, moving V13 to nine. Twice through its ore port, four ore bought one wheat and one sheep. The reserved wood and brick completed the settlement for ten.

```{figure} strategy-figures/closing-board.svg
:alt: Three new roads reach the circled settlement site. The third road takes Longest Road for nine points, and the settlement brings V13 to ten.

Follow the orange roads to the empty endpoint. The same three roads delivered the award and made the last settlement legal. [Move-by-move hand record](strategy-methods.md#closing-data)
```

```{container} strategy-evidence
**Research evidence**

The award-turnover counts cover 752 archived V13 games. The final-point breakdown follows 21 V13 wins with full move records. The orange route is one verified finish you can work through with the cards face up. [Scoring events](strategy-methods.md#finish-data) · [Study design and data](strategy-methods.md)
```
