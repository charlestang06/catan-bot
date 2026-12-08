(beginner-strategy)=
# From the first settlement to the tenth point

A road can reach the right intersection and still cost you the settlement if it spends your last wood. This guide for intermediate players works through that decision and eight others using V13 games and human championship play.

[Opening draft](#draft-a-route-to-your-third-point) · [Settlement races](#fund-the-settlement-before-racing-the-road) · [Robber](#choose-the-robber-hex-before-choosing-the-victim) · [Trading](#reprice-your-surplus-when-the-table-shifts-from-settlements-to-cities) · [Midgame](#in-midgame-choose-the-purchase-that-funds-the-point-after-it) · [Endgame](#near-ten-count-the-whole-winning-turn-before-taking-an-award)

(what-should-your-first-two-settlements-do)=
## Draft a route to your third point

**If your first road can reach a valuable site before a rival, then draft the resources to settle it.** If it takes two more roads to get there, compare that cost with upgrading one of your starting sites to a city.

```{figure} strategy-figures/purchases.svg
:alt: Road then settlement led V13’s opening purchases. City then development card was the second most common pair.

Road followed by settlement was V13’s most common pair of purchases. The two lines below the bars show how quickly a new settlement or a city came into play. [Purchase sequences and timing](strategy-methods.md#purchase-data)
```

**Walkthrough**

Suppose your first site produces ore and wheat. One return pick adds wood and brick, but even after your free setup road the nearest good intersection is two roads away. Getting that point will cost **three wood, three brick, one sheep and one wheat**. You also need the intersection to stay open. If your other pick adds wheat on a different number and gives you a strong site to upgrade, price the city route before committing to expansion. Shorten the first route to an immediately reachable wheat port and the choice can swing back.

```{container} strategy-evidence
**Research evidence**

By its fourth turn, V13 had added a settlement in about **45%** of games and built a city in about **33%**. Some games counted for both. A city opening is a realistic route to your third point when the best expansion site is far away. [Draft strength by seat](strategy-methods.md#draft-data) · [Purchase counts](strategy-methods.md#purchase-data)
```

(what-can-first-and-fourth-seat-do-with-the-starting-hand)=
## In first seat, use an immediate purchase to break a close last pick

**If your last two sites produce about equally well, then choose the starting hand that buys a useful move this turn.** Before giving up a stronger number, point to the spot you could lose by waiting.

```{figure} strategy-figures/first-seat-rates.svg
:alt: On the same 64 boards, first seat bought on turn one in 17.2% of games with its usual pick and 29.7% with the buy-ready pick. Both reached a scoring build by turn four in 65.6%.

Picking for the starting hand let V13 buy on turn one more often. By turn four, both openings had added a settlement or city equally often. [Opening results](strategy-methods.md#paired-data) · [How the first purchase was funded](strategy-methods.md#first-data)
```

**Walkthrough**

On one board played both ways, the usual return site had eight production dots and granted brick, sheep and ore. V13 bought nothing on turn one. The alternative had five dots and granted wood and brick. V13 immediately built a road. Choosing the road-ready site gave up three production dots, an expected three fewer cards per 36 rolls before upgrades or blocks. At your table, trace the road. Does it put you on a contested intersection or open a port before a rival can cut you off? If the route will stay open and its endpoint only duplicates a resource you already produce, keep the eight-dot site.

```{container} strategy-evidence
**Research evidence**

On the same 64 boards, V13 bought on turn one **17.2%** of the time with its usual pick and **29.7%** with the buy-ready pick. The gap is **12.5 percentage points**, or one extra game with a turn-one buy for every eight tested. The experiment showed no clear gain in wins. [Matched outcomes and intervals](strategy-methods.md#paired-data) · [Walkthrough board](strategy-methods.md#walkthrough-positions)
```

## In fourth seat, place the site that pays for your next move second

**If you want a road and only one of your two sites gives you wood and brick, then place that site second.** You keep production from both sites whichever order you choose. If a city is the goal, compare how much ore and wheat each order puts in your hand.

```{figure} strategy-figures/fourth-seat-rates.svg
:alt: Fourth seat started with wood and brick in 28.1% of usual openings and 40.6% when it reversed the sites where useful. Both openings added a settlement or city by turn four in 75% of games.

Swapping the same sites put road materials in hand more often. Both orders reached a new settlement or city by turn four in **75%** of games. [Paired opening results](strategy-methods.md#paired-data)
```

**Walkthrough**

The championship board below offers the same two sites in either order. Place A second and collect three wheat. Place B second and collect wood, brick and sheep. The player chose B, built a road on their first turn, and still produced from the three wheat hexes at A. The cost of that road-ready hand was the wheat they could have held at setup.

```{figure} strategy-figures/opening-board.svg
:alt: Two maps show the same sites and roads. Placing the three-wheat site second grants three wheat. Placing the other site second grants wood, brick and sheep.

The green marker moves with the second pick. The roads and future production stay the same. [Starting hands](strategy-methods.md#opening-board-data) · [Original replay](https://twosheep.io/replay/-Nrm7BoVvcNpjphoWSgU)
```

```{container} strategy-evidence
**Research evidence**

Choosing the order for road materials raised the share of V13 games starting with both cards from **28.1% to 40.6%**, a gain of **12.5 percentage points** across the 64 boards. Championship players made that choice on 50 of the 52 boards where the order mattered. [Human draft counts](strategy-methods.md#opening-board-data) · [Bot outcomes](strategy-methods.md#paired-data)
```

(when-is-a-settlement-worth-racing-for)=
## Fund the settlement before racing the road

**If a rival can close your site before your next turn, then count the cards for the road and the settlement together.** If you can afford both, claim the site now. If the road spends your last wood, check whether it still leads somewhere useful if the rival settles first.

```{figure} strategy-figures/race.svg
:alt: Two of five directly threatened sites closed before V13’s next roll. All 60 observed sites where the rival needed one road stayed open.

A rival can close your site in two ways. In these games, one took the intersection and another settled next door. [Claims and closures](strategy-methods.md#race-data)
```

**Walkthrough**

On its fifth turn in a recorded game, fourth seat held one wood, two brick, one sheep and two wheat. It spent the wood and a brick to extend its road. The new endpoint was legal, but the remaining hand was one wood short of a settlement. The very next player built on a neighboring intersection and closed the endpoint. Before spending in that position, try to secure the second wood or identify another site the road would still serve.

```{container} strategy-evidence
**Research evidence**

When a rival was already in reach, **two of five sites closed** before V13 rolled again. When the rival needed another road, **all 60 stayed open** that turn. Five close races are too few to put reliable odds on yours. [Opportunity counts](strategy-methods.md#race-data) · [Walkthrough position](strategy-methods.md#walkthrough-positions)
```

(where-should-the-robber-go)=
## Choose the robber hex before choosing the victim

**If two hexes let you steal from the same rival, then block the one that costs your opponents more production and spares your own.** If a rival is one purchase from ten, give extra weight to the resource that would pay for it.

```{figure} strategy-figures/robber-board.svg
:alt: Hex A, a 6 brick, would block 15 rival cards per 36 rolls. Hex B would block 12. Both spare V13’s production.

Both marked hexes let V13 steal from the same five-point leader. The 6 brick blocked more rival production at the same cost to V13. [Legal hexes and production](strategy-methods.md#robber-board-data)
```

**Walkthrough**

Each six would have paid the rivals three brick. Over 36 rolls, you expect about five sixes. Leaving the robber there would block about 15 rival cards, three more than the other marked hex. Neither choice blocked V13. V13 chose the brick and robbed the leader. Before making the same move, check who needs brick. A leader who can finish with ore and wheat may give you a better target elsewhere. The block lasts only until the robber moves.

```{container} strategy-evidence
**Research evidence**

When both the sole points leader and a trailing rival could be robbed somewhere on the board, V13 chose the leader about **two times in three**. Check the hex as well as the scoreboard. [Victim-choice graph and counts](strategy-methods.md#robber-data)
```

(what-does-one-card-cost)=
## Reprice your surplus when the table shifts from settlements to cities

**If players are upgrading cities, then look for the player still building roads before you try to sell brick.** Keep the wheat your own upgrade needs. An early brick price can be a poor guide once the best settlement sites are taken.

```{figure} strategy-figures/price.svg
:alt: Five resource-price curves show brick falling toward one-for-one in both human and bot trades while wheat held its price at the championship tables.

Championship buyers paid about **1¼ cards per brick** in rounds 1–5 and about **one card** in rounds 11–15. V13’s brick price fell too. Read each dot as the average price of deals that actually went through. [Prices and sample sizes](strategy-methods.md#price-data)
```

**Walkthrough**

Suppose it is round 12. You hold three ore, a wheat and two brick. One more wheat buys a city. Look for a wheat producer with an unfinished road and offer a brick. Before sweetening the bid, trace the road your payment could fund. If it races you to a port, ask a different seller. A player saving wheat for their own upgrade has little reason to accept even if the table traded one-for-one earlier.

```{container} strategy-evidence
**Research evidence**

In rounds 11–15, **72% of V13’s requests for wheat** got wheat. Only **35% of its requests for ore** got ore, a gap of about **37 percentage points**. If your city depends on finding ore, have a port or bank payment ready in case nobody sells. [Completed prices](strategy-methods.md#price-data) · [Offer-success graph](strategy-methods.md#fill-data)
```

(when-is-a-port-better-than-a-player-trade)=
## Reserve the build cards before choosing between a player, port or bank

**If your port would take cards you need for the build, then offer a player your surplus first.** If that payment could give a rival the win, check whether a 4:1 bank trade lets you finish your own build safely.

```{figure} strategy-figures/trade.svg
:alt: Two sheep to a player or four sheep to the bank left a city affordable. Two wheat to the matching port left the hand short two wheat.

Two exchanges cost two cards apiece. Only the sheep payment left the city funded. [Costs and remaining hands](strategy-methods.md#trade-data)
```

**Walkthrough**

V13 held **four sheep, two wheat and two ore**. It needed one ore. A player would take two sheep. The wheat port wanted both wheat. Paying the player upgraded the city immediately and left two sheep. Using the port meant finding two wheat all over again. The bank would take four sheep and still leave the city affordable. A generic port would take three sheep if you owned one. On this board V13 had only the wheat port.

Now change one detail. Suppose the seller is at nine points with a connected settlement site, and the rolls and trades you have seen suggest sheep is the one card they lack. Paying the bank keeps the city and withholds that opportunity. If the city can safely wait, keeping the four sheep leaves another option next turn.

```{container} strategy-evidence
**Research evidence**

In rounds 1–5, V13 got the card from another player in **86%** of the trades it completed on its own turn. In the hand above, we saw the two-sheep deal and the city. You can check the other choices by laying out the same cards. [Exchange channels by port access](strategy-methods.md#channel-data) · [Recorded hand](strategy-methods.md#trade-data)
```

(how-does-the-plan-change-near-ten-points)=
## In midgame, choose the purchase that funds the point after it

**If a city doubles a site that produces what your next build needs, then consider upgrading before you buy a development card.** Favor a new settlement when it adds a missing resource or a useful port. Buy the card when a Knight or another draw would advance a plan you can name.

```{figure} strategy-figures/spend.svg
:alt: Development cards made up 45 percent of V13 purchases at four or five visible points. Roads made up 46 percent at six or seven.

Follow the road line from four or five points to six or seven. More of V13’s purchases went toward roads as it got closer to ten. [Purchase mix by visible score](strategy-methods.md#spend-data)
```

**Walkthrough**

At five visible points, one V13 hand held one wood, one brick, one sheep, two wheat and three ore. It could pay for a settlement, a city or a development card. V13 upgraded the site on **6 brick, 5 wood and 11 sheep**. That upgrade adds an expected five brick, four wood and two sheep per 36 unblocked rolls. It also left a road in hand. A settlement would have earned the same immediate point. To favor it here, look for a new site whose port, missing resource or exposure to a rival is worth more than that extra production.

```{container} strategy-evidence
**Research evidence**

Roads went from **31% of V13’s purchases** at four or five visible points to **46%** at six or seven, a rise of about **15 percentage points**. That tells you how V13 spent its cards. For your own road, name the site or award it would reach. [Purchase counts](strategy-methods.md#spend-data) · [Walkthrough positions](strategy-methods.md#walkthrough-positions)
```

## Near ten, count the whole winning turn before taking an award

**If an award puts you at nine, then set aside the cards for point ten before you spend on the award.** Count your hidden points too. If the finish needs another player to accept a trade, check for a port or bank route you control.

```{figure} strategy-figures/finish.svg
:alt: Longest Road changed hands in 56 percent of games where it was awarded. Largest Army changed hands in 18 percent.

Once awarded, Longest Road changed hands in about **56%** of games. Largest Army changed hands in about **18%** of games where it was awarded. [Awards and winning actions](strategy-methods.md#finish-data)
```

**Walkthrough**

V13 started its thirteenth turn at seven points. After rolling, it held six wood, four brick and six ore. Put aside **one wood and one brick for the final settlement**. Three roads now fit the budget. The third reached an open site and took Longest Road, moving V13 to nine. Twice through its ore port, four ore bought one wheat and one sheep. The reserved wood and brick completed the settlement for ten.

```{figure} strategy-figures/closing-board.svg
:alt: Three new roads reach the circled settlement site. The third road takes Longest Road for nine points, and the settlement brings V13 to ten.

Follow the orange roads to the empty endpoint. The same three roads delivered the award and made the last settlement legal. [Move-by-move hand record](strategy-methods.md#closing-data)
```

```{container} strategy-evidence
**Research evidence**

In games where each title was awarded, Longest Road changed hands about **38 percentage points** more often than Largest Army. If you can take the road and score your last point on the same turn, nobody gets a chance to take the road back. [Scoring events](strategy-methods.md#finish-data) · [Study design and data](strategy-methods.md)
```
