# Why reinforcement learning struggles in Catan

## TL;DR

Self-play helped our agents beat older copies of themselves. It taught them less reliably how to reach a scoring position against stronger opponents. A win or loss comes long after the placements, roads, and trades that set up the result. Search can help a learned policy compare complete plans, including the trades and builds they depend on.

## Creating scoring opportunities

Suppose you have one wood, one sheep, one wheat, and a spare ore. You have a road to a legal settlement site, but need brick. Trading the ore for brick funds the settlement. Giving up wheat for brick leaves you one card short. The same trade can also help the other player build something.

Earlier choices determine whether this turn is possible. Your opening placements shape which resources you receive. A road opens a site, and a rival can claim it while you wait for brick. A useful bot needs to create these opportunities across many turns. [Follow a trade into a build](architecture.md) · [What the bot can see](concepts.md#what-the-agent-sees)

In one early study, a learner given extra rewards for progress went more than half its games without a legal settlement or city purchase after setup. It built most times that a purchase was available and completed many trades. Its weaker opening and shortage of scoring opportunities were both measurable. The study did not isolate how much of the shortage came from setup. [Early self-play evidence](evidence.md#early-self-play)

## Learning which decisions mattered

A learner trained on who wins gets little direct feedback about which earlier action would have changed the result. Dice, hidden cards, and other players' decisions intervene between building a road and scoring at its destination. Researchers call this problem **credit assignment**.

Giving earlier feedback for points, production, and build readiness did not clearly improve wins over equally long training that rewarded only the winner. Both agents learned to beat earlier copies of themselves and went winless against three [rule-based planners (V8)](v8.md) in the historical single-offer evaluator. In a later study with the [learned-score planner (V9)](v9.md) and a multi-offer market, more self-play produced uneven results. [Self-play comparisons](evidence.md#early-self-play) · [How we compare policies](method.md)

## Teaching complete turns

A simulation teacher can show the learner what happens after each decision. It can replay a turn where the bot offers ore for brick and builds, or keeps its hand and waits. Both plans can begin on the same board with matching dice and plausible hidden cards.

At the same training budget, whole-turn teaching won more games than ordinary self-play in the [price-ladder (V10)](v10.md) field. The methods tied in the [experimental V11](v11.md) field. That result shows why the choice of opponents matters when evaluating what the learner picked up. {repo}`Whole-turn teaching results and limitations <docs/neural-policy-results.md#what-changed-wins>`

## Architectures worth testing

**Learned scores with a search over plans.** Use the board, current hand, and legal choices to find promising moves. Search can compare paths such as waiting for brick, trading and building now, or reserving a different site. A learned value model estimates the promise of unfinished plans. Exact search can verify a winning sequence when all of its steps are already available. The [compact learned bot (V11)](v11.md) has a separate check for a winning turn, while [Compact256 (V12)](v12.md) uses a model to guide its move search. Search over complete build plans is a direction to test. [How the agent chooses](concepts.md#how-the-agent-chooses)

**Trade decisions that account for all four seats.** Compare making an offer, changing the price, and waiting. In each plausible assignment of hidden cards, ask who could pay and what the deal could let each player build. A price that funds your settlement can also fund a rival's winning road. The [counteroffer policy](v11.md#how-it-prices-offers-and-counteroffers) tried the hidden-hand part of this idea. Its confirmation did not establish a strength gain. [How player trades work](concepts.md#player-trades)

**A simulation teacher and a fast policy.** Run the expensive comparisons during training, then teach a smaller model which branches the search prefers. This may give a policy more useful examples at the same playing-time budget. So far, whole-turn teaching helped in one of two tested lineups, while a separate learner taught from individual spending choices showed no clear gain over its starting checkpoint. [Spending and whole-turn evidence](evidence.md#learning-from-alternative-moves)
