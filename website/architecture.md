# How a turn works

The **referee** knows the full game state and enforces the rules. The **policy** sees a snapshot from one player's seat and chooses what that player should do.

```text
                Referee
                   |
      board + own cards + legal moves
                   v
                Policy
              /        \
        choose a move   propose a trade
              \        /
                   v
       Referee applies the result
                   |
          updated player view
```

The [adapter guide](adapters.md) traces the path from a JSettlers seat to the Python policy and back.

## Follow a turn

Suppose the agent has wood, sheep, and wheat. It needs brick for a settlement and has an open site connected to its road. This is an illustrative position.

1. **Read the position.** The agent can see the site, road, and cards in its own hand. It can see how many cards each rival holds.
2. **Check the available moves.** Building the settlement becomes legal once it has brick. It can choose another legal move or try a trade.
3. **Price the trade.** The market policy asks which rivals might have brick and what they might take in return. Selling the wheat would make the settlement unaffordable again.
4. **Resolve the offer.** Invited players see their own copies of the offer and respond. The market can settle with one eligible partner per offer.
5. **Read the board again.** After a trade or build, the agent gets a fresh view and chooses its next action. It can build, trade again within the turn limit, or end its turn.

## What the agent can infer

- A public trade reveals which cards changed hands. A hidden steal reveals a transfer without telling every observer the resource.
- A **belief** represents possible rival hands consistent with information available to the acting player. The agent can use it to estimate whether someone can pay.
- A rival who can pay can still decline. The trade policy treats ability to pay and willingness to trade as different questions.
- Some native benchmark opponents receive privileged state. Check the rules of a matchup before interpreting its results.

## Where decisions go

| Decision | Role |
| --- | --- |
| Starting settlement and road | Establish production and leave useful expansion routes. |
| Roll or play a card | Handle the current phase, including possible Knight plays. |
| Discard or move the robber | Keep useful resources, block production, and pick a legal victim. |
| Build, buy, trade with the bank, or wait | Spend resources on points or future production. |
| Make, answer, or settle a player trade | Decide what to exchange, with whom, and when to stop asking. |
| Finish the game | Preserve a sequence that can win on this turn when the policy proves one. |

The [version guide](agents.md) shows which rule, model, or search handles each of these decisions.

{repo}`Simulator source <src/colonist_rl/simulator.py>` · {repo}`Market source <src/colonist_rl/dynamic_market.py>` · [Python reference](reference.rst)

### Follow an offer through the implementation

The simulator reads a seat-specific {py:class}`~colonist_rl.contracts.Observation` with its current legal actions. {py:meth}`~colonist_rl.dynamic_market.Market.response_view` builds the invited seat’s view, then {py:meth}`~colonist_rl.dynamic_market.Market.select` checks the proposer’s choice before settling.

```{literalinclude} ../src/colonist_rl/dynamic_market.py
:language: python
:pyobject: Quote.for_seat
:dedent:
:caption: Quote.for_seat in dynamic_market.py
```

Follow {repo}`the simulator’s observation builder <src/colonist_rl/simulator.py::FourPlayerGame.observe>`, {repo}`the seat-specific offer conversion <src/colonist_rl/dynamic_market.py::Quote.for_seat>`, and {repo}`the test that settles one seller and then makes another trade <tests/test_dynamic_market.py::test_two_willing_sellers_one_settlement_then_another_trade_and_purchase>`.
