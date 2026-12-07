# Concepts for building a Catan bot

A bot sees the game from one seat and chooses what to do next. These terms explain how the simulator turns that choice into a game action. For a full example, [follow a trade that funds a settlement](architecture.md).

## What the agent sees

- The **referee** runs the game. It tracks each hand, enforces the rules, and applies rolls, moves, and trades.
- An **observation** is the view the referee gives to one seat. It includes the public board, that player's own hand, and the choices available at that moment. A **legal action** is a choice the referee permits, such as building on a specific site.
- A **belief about an opponent's hand** describes which hidden cards that player might hold. A four-card hand could contain the brick you need. Whether the player has brick and whether they would sell it are separate questions.

The board code calls an intersection a **vertex** and a road location an **edge**. A tile is the hex that produces a resource. See the [board and observation types](reference.rst).

## How the agent chooses

- A **policy** chooses an action from the observation. It can follow rules, consult a learned model, or search possible continuations.
- A **value model** scores a position or outcome. Some models estimate the chances that each of the four players will win.
- **Lookahead** plays out possible futures to compare today's choices. In tree search, a **visit** is one pass through the search tree. A 256-visit budget limits search for a decision. It does not mean 256 completed games.
- A **checkpoint** is a saved set of learned weights. A study freezes a checkpoint so each game tests the same player.

[Compare how the bots choose moves](agents.md).

## Player trades

An **offer** names the cards the acting player gives and wants in return, and who can reply. A **counteroffer** proposes different terms. The **buyer** is the player seeking a trade on their turn. A **seller** is a rival responding to it. When the referee **settles a trade**, it transfers the cards for one deal. A **settlement** on the board is the building.

A **bank trade** exchanges cards with the bank at the applicable rate. A **player trade** requires another player to agree. The rules for how often a bot can ask, revise, or counter depend on the [game environment](adapters.md).

## Comparing games

The **focal seat** is the seat occupied by the policy under test. The **opponent lineup**, sometimes called a **field**, is the set of players it faces. In a **matched comparison**, both policies get the same board and focal seat, with the same opponent lineup and assigned random streams. That makes it easier to tell whether a change wins on assignments the earlier bot lost.

[See how a matched comparison works](method.md).
