# How a turn works

The agent picks a move. The **referee** runs the game, checks legality, and applies the result. It gives the bot an **observation**, a snapshot of the board, the bot's own cards, public information about rivals, and the moves currently legal for that seat. The **policy** is the code or model that decides what to do with that view.

For an opening-to-market walkthrough, read [Inside V11 and V12](v11-v12-architecture.md).

## Follow a turn

Suppose the agent has wood, sheep, wheat, and a spare ore. It has a road to an open settlement site that meets the distance rule. It needs one brick to build there.

1. **Read the position.** The observation shows the road, site, current hand, and legal moves. A settlement at the site is still too expensive.
2. **Make an offer.** The policy can offer the spare ore for brick. It decides whom to ask and whether the deal is worth making, including what the recipient could do with the ore.
3. **Resolve the exchange.** Each invitee sees the offer from their own seat. The referee settles a valid exchange through the host's trade rules. If the offer goes unpaid, the bot may try a different price, choose another move, or end the turn.
4. **Choose again.** After payment, a fresh observation shows the brick and the newly legal settlement. The policy can now build. After the build, the referee updates the board again.

The [browser walkthrough](jsettlers-walkthrough.md#from-an-offer-to-a-build) shows how this trade looks to a person. The [adapter guide](adapters.md) shows how the referee and the policy pass decisions between them.

## What the agent can infer

The agent can see the size of another player's hand. Visible rolls and completed trades help it estimate what is in that hand. A hidden steal leaves some uncertainty about which card moved. A **hand belief** describes the remaining possibilities. The bot can use it to estimate whether someone might have brick, while recognizing that a player who holds brick can still decline the offer. [Read more about the information a seat can use.](concepts.md#what-the-agent-sees)

## Where decisions go

| Point in the game | What the policy decides |
| --- | --- |
| Starting placement | Where to produce resources and which direction to expand. |
| Roll, discard, or robber prompt | How to act in the phase the referee presents. |
| Spending after a roll | Whether to build, buy a card, trade with the bank, or save the hand. |
| Negotiation | Whom to invite, which terms to offer, or how to reply. |
| A possible win on this turn | Whether a sequence of legal moves can reach ten points now. |

Some bots use explicit rules. Others add a model that scores positions or a search that tries moves in a simulator. See [how these methods fit together](concepts.md#how-the-agent-chooses) and [which bot uses each one](agents.md).

### Follow an offer through the implementation

In the simulator, the referee supplies a seat-specific {py:class}`~colonist_rl.contracts.Observation`. The market uses {py:meth}`~colonist_rl.dynamic_market.Market.response_view` to build an invited player's view and {py:meth}`~colonist_rl.dynamic_market.Market.select` to check the proposer's choice of partner.

{repo}`Observation builder <src/colonist_rl/simulator.py::FourPlayerGame.observe>` · {repo}`Offer from either seat <src/colonist_rl/dynamic_market.py::Quote.for_seat>` · {repo}`Trade and purchase test <tests/test_dynamic_market.py::test_two_willing_sellers_one_settlement_then_another_trade_and_purchase>` · [Python API](reference.rst)
