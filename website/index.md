# Catan Bot

## Featured article

### From the first settlement to the tenth point

Nine decisions for intermediate Catan players, from a contested settlement to a three-road finish.

[Read the strategy guide](catan-strategy.md)

```{image} strategy-figures/closing-board.svg
:class: strategy-cover-board
:alt: The three roads that reached the winning settlement in a recorded V13 game.
```

## Start here

Catan Bot plays four-player Catan and includes a simulator for testing its decisions. The bot chooses where to build, what to buy, and what to trade using the information available from its own seat.

- **Run a game.** [Simulate one game](run.md) to see the output, or [play against three bots](jsettlers-walkthrough.md) in your browser.
- **Follow a decision.** [See how a bot turns a trade into a settlement](architecture.md). The [concepts guide](concepts.md) explains the terms used in the code and studies.
- **Test a change.** [Compare two bots on matched boards](method.md), then use the [repository map](repository.md) to find the code and tests for the behavior you want to change.

## Explore the policies

The bots share the same basic decision loop, but differ in how they choose a move or price a trade. [Compare the playing styles](agents.md) to see what each version adds and where to run it.

[Browse experiments by question](experiments.md) or read [why reinforcement learning struggles in Catan](reinforcement-learning.md).

## Browse the repository

- [Find a shared data type in the Python API](reference.rst).
- [Find the original study or release report in the archive](archive.md).
- {repo}`Open the project README <README.md>` or {repo}`check the dataset descriptions <datasets/README.md>`.

```{toctree}
:caption: Get started
:maxdepth: 1
:hidden:

catan-strategy
run
Play in the browser <jsettlers-walkthrough>
Bot concepts <concepts>
```

```{toctree}
:caption: How the bot works
:maxdepth: 1
:hidden:

architecture
v11-v12-architecture
agents
adapters
```

```{toctree}
:caption: Study a change
:maxdepth: 1
:hidden:

Evaluation and training <method>
Experiments <experiments>
Reinforcement learning <reinforcement-learning>
External benchmark <sota>
Evidence notes <evidence>
Strategy paper methods <strategy-methods>
```

```{toctree}
:caption: Reference
:maxdepth: 1
:hidden:

Repository map <repository>
reference
Archive <archive>
```
