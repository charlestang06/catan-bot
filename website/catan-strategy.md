(beginner-strategy)=
# From the first settlement to the tenth point

You’re fourth to place. One intersection touches three wheat hexes. Another touches wood, brick, and sheep. You can have both. **Which one do you place second?**

```{figure} strategy-figures/opening-board.svg
:alt: A championship board shows two fourth-seat sites. Placing A second grants three wheat. Placing B second grants wood, brick, and sheep.

Both maps show the same two sites. The green marker shows the second settlement, whose three neighboring hexes supply the starting hand. [Board data](strategy-methods.md#opening-board-data)
```

The tournament player chose B second and built a road after their first roll. In the 105-game championship archive, exactly one ordering gave fourth seat both road materials on 52 boards. **Players took that ordering on 50 of the 52.** At the table, lay out the two possible hands before choosing your order. [Original replay](https://twosheep.io/replay/-Nrm7BoVvcNpjphoWSgU) · [All 105 fourth-seat orderings](strategy-methods.md#opening-board-data)

Does a faster start keep paying off? We studied the latest released bot, V13, using 752 archived games, recorded 64 more games with every offer and payment, and tested two opening tactics on 64 fresh boards. V13 uses the same board search as V12 and adds a buyer that evaluates competing trade replies. It played against one V12 and two V11 bots. The human comparison comes from a single season of Division 1 championship play. The aim is ten victory points. You start with two one-point settlements. Upgrading a settlement to a two-point city adds one point. A *turn* belongs to one player. A *round* gives all four players a turn. [V13 release](https://github.com/charlestang06/colonist-rl/releases/tag/v13.0.0) · [Study methods and data](strategy-methods.md)

## What should your first two settlements do?

The draft goes **1 → 2 → 3 → 4 → 4 → 3 → 2 → 1**. First seat gets the whole board to choose from, then watches six settlements go down before picking again. Fourth seat sees fewer choices but can plan both sites and roads together.

Start by counting the dots under the adjacent numbers. A 6 has five dots because five of the 36 equally likely dice combinations make six. A settlement beside a 6 therefore expects five cards per 36 rolls while that hex is producing. A city earns twice as much. Add the dots at a site, then look at *what* they produce. Ten dots of wood and brick leave a different problem from ten dots of ore and wheat. [Base-game rules](https://www.catan.com/understand-catan/game-rules)

```{figure} strategy-figures/draft.svg
:alt: Paired lines show average production dots by pick and seat, then resource types covered and starting cards received.

**First seat took the most production dots on its first pick and the fewest on its return** in the human games, averaging 11.6 and 8.2 respectively. Fourth seat’s two sites were much closer, at 10.3 and 9.9. The lower panels count distinct resources across the pair and cards from the second site. [Opening data by seat](strategy-methods.md#draft-data)
```

Before choosing your first road, point to the intersection where you hope it will end. The distance rule leaves each neighboring intersection empty. At your second placement, ask which missing resource would keep that road from becoming a point. A settlement costs one each of wood, brick, sheep, and wheat. A city costs three ore and two wheat.

```{figure} strategy-figures/purchases.svg
:alt: Ranked bars show the five most frequent pairs of opening purchases. Two cumulative curves show how soon V13 added a settlement or city.

**Road followed by settlement was V13’s most common opening**, the first two paid purchases in 315 of 752 games. By its fourth turn it had added a settlement in 342 games and a city in 247. A game can count on both curves. [Purchase sequences and timing](strategy-methods.md#purchase-data)
```

These observations give you two credible starts to look for on your board. A wood-and-brick opening needs somewhere to settle. An ore-and-wheat opening can upgrade one of the two sites you already own.

## What can first and fourth seat do with the starting hand?

**First seat gets the last pick and the first normal turn.** We kept its first settlement fixed and changed how it chose the eighth placement. The alternative counted the first-roll combinations that would pay for a road, development card, or city. V13 then decided whether to spend. A development card costs one sheep, wheat, and ore.

```{figure} strategy-figures/first.svg
:alt: Bars compare how the first seat could afford its actual first-turn purchase under ordinary V13 and an opening that prioritizes immediate affordability.

**The starting hand alone covered 17 first-turn purchases with the alternative, up from six.** In the remaining first-turn purchases, the roll covered the shortfall. Each opening column adds up to 64 games, including turns when V13 kept its cards. [Starting hands and first purchases](strategy-methods.md#first-data)
```

**Fourth seat can change its hand while keeping both sites and roads.** We reversed V13’s two settlement-and-road pairs only when doing so newly supplied wood and brick. Both experiments followed every board to the end.

```{figure} strategy-figures/paired.svg
:alt: Paired estimates with uncertainty intervals compare the two opening tactics against ordinary V13 on the same boards.

**Both tactics improved starting hands for their intended purchases.** Right of zero means the tactic produced the outcome more often. The intervals for winning extend across zero for both seats. Each interval resamples the 64 matched boards. [Paired outcomes and uncertainty](strategy-methods.md#paired-data)
```

```{include} strategy-opening-results.inc
```

At the table, use a ready-made purchase to break a close first-seat choice. If you would give up a productive site, count how many future rolls would pay you there. In fourth seat, lay out both starting hands and name the intersection your first road would reach. The experiment found a more reliable road grant. It left the fourth-turn scoring total level.

## When is a settlement worth racing for?

Follow the other player’s roads as well as your own. A rival can close your target by settling *on* it or *next to* it. If you can both reach it now, buying a development card first gives the rival a turn to take it. If the rival still needs two roads, you face a different decision.

```{figure} strategy-figures/race.svg
:alt: Two of five directly contested site opportunities closed, compared with zero of 60 when a rival needed another road and zero of 189 observed farther-away opportunities.

In the archive, V13 built 90 settlements directly within a rival’s reach. In the new games we also followed reachable sites that V13 left open at turn end. **Two of five directly threatened sites closed** before V13 rolled again. One rival took the site itself and one built next door. The five opportunities are a small sample. Fifteen farther-away observations ended with the game and are omitted from the bars. [Settlement opportunities](strategy-methods.md#race-data)
```

A reachable site can still be unaffordable. Trace the rival’s connected roads, look for a spot next door where they could settle, and pick a fallback site before spending.

## Where should the robber go?

When you roll a 7 or play a Knight, move the robber to a new hex. Buildings touching it stop collecting from that hex until the robber moves again. **First, choose a hex.** Count the production you would block for every adjacent player. **Then, choose a victim.** Among opponents on that hex with a card to steal, consider whose next purchase matters most. The stolen resource is random.

```{figure} strategy-figures/robber-board.svg
:alt: On a recorded position, blocking the 6 brick cuts an expected 15 rival cards per 36 rolls. Blocking another legal hex cuts 12. Both leave V13’s production intact.

**V13 blocked the 6 brick and stole from the five-point leader.** Three units of rival production touched that hex. If the robber stayed there for 36 rolls, the block would cost rivals 15 cards on average. Its actual effect lasts only until the robber moves. [All legal tiles in this position](strategy-methods.md#robber-board-data)
```

```{figure} strategy-figures/robber.svg
:alt: V13 stole from the sole public leader in 70 of 109 decisions and from a joint leader in 55 of 84 decisions when a lower-scoring rival could also be robbed.

Of 109 decisions with a sole public leader and a lower-scoring victim available, V13 robbed the leader 70 times and another opponent 39 times. Choosing the hex can determine which victims are available. A rival’s visible score is one clue. The number on the hex, cities around it, and the cost of blocking yourself give you three more. [Victim-choice counts](strategy-methods.md#robber-data)
```

## What does one card cost?

If you pay two sheep for one ore, the ore costs two cards. If one wheat buys two wood, each wood costs half a card. The graphs use the price the players actually **paid**, including revised deals. A round includes four turns. Read across a resource to see how its price changed, or down a column to compare resources at the same table.

```{figure} strategy-figures/price.svg
:alt: Five aligned time-series panels compare paid prices for wood, brick, sheep, wheat, and ore in human championships and in V13 purchases.

**Early ore cost V13 more than early wood.** In rounds 1–5 it paid 1.55 cards per ore across 28 purchases and 1.03 per wood across 31. Tournament buyers paid 1.11 per ore across 31 purchases. The horizontal line marks one-for-one. Shading gives 95% board-bootstrap intervals. The counts beneath each panel are completed deals. By rounds 16–20, 70 of 105 championship games and 28 of 64 V13 games were still running. Only 14 championship games and two V13 games reached round 21. Gaps mark limited evidence. [Prices, trade counts, and boards still playing](strategy-methods.md#price-data)
```

Brick became cheaper as these games progressed. Championship buyers paid an average of 1.25 cards per brick in rounds 1–5 and 0.98 in rounds 11–15. V13’s corresponding prices were 1.28 and 1.02. Wheat held its value in the same windows, averaging 1.24 and 1.25 at the human tables. If you stockpile brick for trading, check who still has open settlement sites. A player upgrading cities has more reason to pay for wheat.

```{figure} strategy-figures/fill.svg
:alt: Five resource charts show the fraction of V13 offers for one resource type that obtained some of that resource, by round.

**V13 found a seller for wheat more often than for ore in rounds 11–15.** It obtained ore on 13 of 37 requests and wheat on 18 of 25. Those rates reflect the prices V13 chose to offer and its opponents’ willingness to sell. The counts under the graph include unanswered offers. The championship replays record completed trades, so this figure uses V13’s full offer logs. [Offer success and uncertainty](strategy-methods.md#fill-data)
```

When you need one card, think about who produces it and what your payment buys them. A player with plenty of ore might still keep the third ore for a city. An unanswered offer tells you something about those terms at that moment. It gives you a reason to try a different partner, a different payment, or your port.

Building V13 let us test one trading decision in isolation. V12 still proposes the deal. When two policies disagree about the replies, V13 compares the available payments with walking away. Across 640 matched seats, V13 won 231 games and V12 won 240. The uncertainty interval included both a small gain and a loss for V13. For a beginner, the decision worth borrowing is to compare the hand each reply would leave before accepting. [How the buyer works](v13.md#how-v13-chooses-a-price) · [Matched results](strategy-methods.md#which-games-count)

## When is a port better than a player trade?

With a matching resource port you can pay two of that resource for one of another type. A generic port takes three identical cards. The bank takes four identical cards. A player can agree to other terms and gets to spend your payment.

```{figure} strategy-figures/channels.svg
:alt: Stacked bars count completed player, 2-to-1 port, 3-to-1 port, and bank exchanges across rounds, split by whether V13 held a port.

**Players supplied most of V13’s early trades.** In rounds 1–5, 195 of its 227 completed exchanges on its turn were with players. In rounds 11–15, player deals supplied 140 of 235. Each bar counts transactions, so shorter late bars also reflect games ending. [Trade channels by round and port access](strategy-methods.md#channel-data)
```

Here is the choice in one actual hand. V13 held **four sheep, two wheat, and two ore**. It wanted one ore for a city and owned a wheat port.

```{figure} strategy-figures/trade.svg
:alt: One ore cost two sheep from the accepting player, two wheat at the matching port, or four sheep at the bank.

The player and the port each wanted two cards. Paying the player preserved the wheat for the city. [Every option and remaining hand](strategy-methods.md#trade-data)
```

V13 paid another player **two sheep**, upgraded the city, and kept two sheep. The wheat port would have taken both wheat, leaving the city unaffordable. The bank would have taken all four sheep and still allowed the city. Waiting would have kept the whole hand, one ore short. The seller collected the two sheep. At a human table, check whether your payment supplies a rival’s next build, especially near ten points. Lay aside the cards for the intended build *before* deciding what you can afford to offer. A 4:1 can be worth paying if it secures a contested site or the tenth point this turn. If none of your exchanges would enable the build, waiting keeps your options open.

## How does the plan change near ten points?

```{figure} strategy-figures/spend.svg
:alt: V13’s purchase mix changes with visible score. Development cards account for 122 of 274 purchases at four or five points, and roads account for 67 of 147 at six or seven.

At four or five visible points, development cards accounted for 45% of V13’s paid purchases. At six or seven, roads accounted for 46%. Each percentage uses all purchases in that score band, including purchases by eventual losers. [Purchases by visible score](strategy-methods.md#spend-data)
```

Midgame is a good time to price the *next point after this one*. A city doubles production at a site you already own. A settlement can add a new resource or port. A development card can put you closer to Largest Army, but drawing a Knight is only one possible outcome and playing it takes another turn. Largest Army requires at least three played Knights. Longest Road requires a continuous route of at least five roads. Each title is worth two points, and a challenger has to beat the current holder’s count. Before buying a road, name its destination or count the roads you need to take the title.

```{figure} strategy-figures/finish.svg
:alt: Winning-turn actions, title turnover, and actions crossing nine and ten points. Longest Road changed hands in 413 of 744 games in which anyone held it.

A city was the last paid purchase on 73 winning turns with no new award for V13. Longest Road changed holders in 56% of games in which it was awarded. Largest Army changed holders in 18%. The bottom panel follows the final crossings of nine and ten actual points in the 21 wins with full traces. [Winning turns, title changes, and scoring events](strategy-methods.md#finish-data)
```

```{figure} strategy-figures/closing-board.svg
:alt: A recorded final board shows V13 taking Longest Road to go from seven to nine, then building a settlement to reach ten on the same turn.

V13 entered its thirteenth turn with seven points. It laid the three orange roads in sequence. The third reached an empty settlement site and took Longest Road for two points. V13 still lacked wheat and sheep. Its ore port supplied one of each for four ore, and the settlement made ten before another player could act. [Closing sequence](strategy-methods.md#closing-data)
```

Before spending at eight or nine points, count your private victory-point cards and lay out a legal sequence to ten. **Can you finish this turn with the hand you already have, a trade someone has actually accepted, or a port you own?**

[Read the methods, limitations, and figure data](strategy-methods.md)
