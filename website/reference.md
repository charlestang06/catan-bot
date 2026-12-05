# Python reference

These immutable records are the boundary between the simulator, adapters, and policies. The engine can use these records to describe a decision without giving the policy a mutable engine object.

## Observations

```{autoclass} colonist_rl.contracts.Observation
```

```{autoclass} colonist_rl.contracts.DecisionContext
```

## Actions and offers

```{autoclass} colonist_rl.contracts.Action
```

```{autoclass} colonist_rl.contracts.TradeOffer
:members: for_player
```

Amounts are five-element vectors ordered wood, brick, sheep, wheat, and ore. A trade offer's `give` and `receive` are from the proposer's perspective. [Read the complete contracts](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/contracts.py).
