# Inside V11 and V12

You have a settlement on strong ore and wheat, a road toward an open site, and enough resources to build a settlement except for brick. Should you ask for brick, buy a development card, or wait? A Catan player weighs the build, the chances of finding a seller, and what the seller could do with the payment. The software makes those judgments in different parts of the turn.

Follow the seat through setup and then through that trade. The positions and card counts in the walkthrough are illustrative. The final section uses recorded games.

**V11 Practice** means the posterior-counteroffer player. **V12** is the released native Compact256 player. The batch-market study replaced its native market and tested a separate spending arm. Compact256 with V11 pricing is another configuration, pairing Compact256 search with the V11 market.

## Start with the seat’s view

The **referee** holds the true game state and applies the rules. For each decision, it gives the player a **view** containing its own cards, visible board and player information, and the legal options for that phase. A **policy** is the code that chooses among those options. The market also asks whom to invite or which willing seller to pay.
V11 tabletop Practice builds this view in Python from public steps and the seat's
private cards. V12's bridge maintains a referee replica for the native worker.
The worker's fair search samples hidden cards from the acting seat's evidence.

```text
Public events and own cards
            |
            v
   Seat view and hand beliefs
            |
            +--> Setup or ordinary play --> Choose a legal move
            |
            +--> Domestic market ---------> Offer, reply, or choose a deal
                                                      |
                    Updated seat view <-- Referee applies the result
```

A player trade and an ordinary move can happen in the same turn. When a trade settles, the player gets a new view with the updated hand and legal moves. The pricing crossover keeps the ordinary search code and swaps the market policy at this boundary. [Follow the referee and adapter](architecture.md).

## Place both settlements and roads

Imagine taking an ore–wheat site on the outward pass of snake setup. By the time the order reverses, rivals may have taken the best brick site you had in mind. On the return pass, the actual board and your first settlement now determine what complements your production. The second settlement also grants starting cards from adjacent producing hexes. The road adds another choice. Two road directions can start next to the same settlement and lead to sites with very different competition.

**V11 Practice** splits these jobs. Its small settlement model scores the sites that are legal now. It learned from placements chosen by Lanzenbrecher search, a technique called *imitation learning*. The V9 road planner handles the starting road. Each placement is a fresh decision on the board at that point in the draft.

**Compact256** uses model-guided tree search for both setup and ordinary play. A tree represents alternative moves and the positions they can lead to. The model helps guide which branches to inspect and evaluate. A *visit* is one search iteration. Compact256 uses a 4-bit representation of the learned graph weights and a budget of 256 visits. The batch-market study kept the same setup and search configuration in both arms. [V11 player](v11.md) · [V12 native search](v12.md)

## Reconstruct what rivals could hold

After setup, public production, builds and completed trades provide clues about rivals’ hands. Suppose Blue has one remaining resource card. Given the visible history, it could be wheat or wool. A public build spends a known basket. A steal between two other players moves a card but can leave its type hidden from your seat.

V11’s Python belief ledger keeps **weighted possible worlds**. A world is one assignment of whole cards to the seats. Its weight represents how plausible the assignment is given the observations. The ledger narrows the possibilities with known payments, observed card counts and available resource totals. A hidden transfer can leave multiple assignments alive. This bounded collection is an approximation, especially when the number of possible hands grows.

A **forecast** answers a question about what happens next. Will a rival deny the open site before your next turn? The hand belief gives you possible starting inventories. A denial forecast also needs to account for whether a rival can reach the site and choose to build there within the window. Other studies forecast opening production or rival hands. Treat these as separate research results when reading the V11 and V12 comparisons. [Forecast experiments](experiments.md).

## Price the brick and resolve the trade

Suppose you have lumber, wool and two wheat. Offering one wheat for one brick leaves exactly the hand for the settlement if the trade goes through. The price is payable from your hand, but Blue can sell brick only in worlds where Blue holds it. Another rival might hold brick and still decline because it completes their own road or settlement.

V11 starts from its V10-derived price ladder. When it evaluates a candidate original price or counteroffer, it can score both sides in the plausible **whole-card hands that can pay**, then average the scores by their weights. For example, whether the seller still holds wheat after selling brick can determine whether they can upgrade to a city. A fractional average hand can obscure that threshold. If no usable sampled hand supports the price, V11 falls back to a bounded-hand estimate. A counteroffer can change the basket, and the buyer can choose among payable original and revised terms.

Native Compact256 uses its worker for market decisions. The V12 trade experiment replaces that market policy with a batched evaluator for bids, replies and which payable deal to take. Batching lets it score multiple candidates together. In the frozen simulator protocol, the proposer can make up to three offers and chooses among replies before the referee transfers cards. A reply depends on what the other player can pay and what they are willing to sell. These are different measurements. [V11 prices and counteroffers](v11.md).

## Choose what to do after the market

Once the brick arrives, the ordinary policy sees the newly legal settlement. It still has a choice. It can settle now, build a road toward a better site, spend toward another goal, or pass if that is legal. V11 Practice scores ordinary moves with a compressed Lanzenbrecher model and has a separate same-turn win proof. A proof verifies a legal winning sequence under the current rules. Compact256 uses its model-guided tree for the ordinary move.

V12’s trade-only arm uses that same Compact256 move policy after the offer. Its spending experiment adds an override after search. One check protects a proven winning move. Another can keep the native road if it has a strictly shorter public route to an unheld Longest Road within three legal placements. In one recorded pair the alternative road enabled an immediate settlement, while the native route later won Longest Road and the game. The road guard did not intervene in that panel. This is why a move audit looks at what the action enables over several turns as well as what it builds immediately.

## Read the results at the right level

**V11 pricing on Compact256.** On 16 matched boards against three V11 Practice players, V11 won 15/64, native Compact256 won 27/64, and Compact256 with V11 pricing won 23/64. Native Compact256 versus V11 compares whole players. The pricing crossover keeps Compact256 search in common and reduced focal bid-through-move p95 from 115.4 to 73.7 ms. A p95 is the time at or below which 95% of measured decisions finished. The crossover’s paired win interval against native Compact256 included both gains and losses. {repo}`V12 release comparison <docs/experiments/v12-release/README.md>`

**V12 batch trading.** On eight fresh boards against three genuine 64-visit Lanzenbrechers, the two arms used the same Compact256 graph and search budget. Batch trading reduced wall-clock bid-through-move p95 from 164.5 to 100.2 ms, including time spent waiting for opponent replies. It posted 1,274 offers and completed 65 purchases. Native trading posted 580 and completed 129. On 581 batch offers no invited seller could pay, versus 11 native offers. Both arms resolved every game. Batch trading won 8/32 versus 7/32, with a paired 95% interval of −6.25 to +12.50 percentage points. It missed the promotion gate. {repo}`Paired batch-market results <docs/experiments/v12-batch-market/trade-result.json>` · {repo}`Market receipts <docs/experiments/v12-batch-market/trade-market.json>`

Each board was played from all four focal seats in both arms. Matching lets you ask whether the same board and chair improved when a component changed. The uncertainty calculations keep all chairs from a board together. When reading a result, follow the chain from a changed prediction or score to a changed action, then to a paid trade or build, and finally to the matched result. The V12 market changed offer traffic, purchases and latency more clearly than it changed wins.
