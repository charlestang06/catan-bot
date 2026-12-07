# Colonist RL

Colonist RL is a four-player Catan agent. It sees the board, its own cards, and public events. It uses that information to choose where to build, what to buy, and whom to trade with.

## Start here

- [Simulate a game](run.md) or [play against three bots](jsettlers-walkthrough.md).
- [Follow a turn from the roll to a trade and build](architecture.md).

## Explore the policies

- [Compare V8 through V13](agents.md) to see what changed in openings, ordinary play, and trading.
- [Read why reinforcement learning struggles in Catan](reinforcement-learning.md).
- [Find matched-game results and original experiments](experiments.md).
- [Find the code, tests, and data behind a feature](repository.md) or [browse the Python API](reference.rst).

## Browse the repository

- {repo}`Project README <README.md>` and {repo}`Python package <src/colonist_rl>`
- {repo}`Integration guides <integrations>` and {repo}`test suite <tests>`
- {repo}`Dataset README <datasets/README.md>` and [research archive](archive.md)

```{toctree}
:caption: User guide
:maxdepth: 1

run
jsettlers-walkthrough
architecture
adapters
repository
agents
```

```{toctree}
:caption: Research
:maxdepth: 1

experiments
reinforcement-learning
sota

method
```

```{toctree}
:caption: Reference
:maxdepth: 1

reference
archive
```
