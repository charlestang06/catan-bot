# Colonist RL

Colonist RL is a four-player Catan agent. It sees the board, its own cards, and public events. It uses that information to choose where to build, what to buy, and whom to trade with.

## Start here

- [Simulate a game](run.md) or [play against three bots](jsettlers-walkthrough.md).
- [Follow a turn from the roll to a trade and build](architecture.md).

## Explore the policies

- [Compare V8 through V11](agents.md) to see what changed in openings, ordinary play, and trading.
- [Find matched-game results and original experiments](experiments.md).
- [Browse the Python API](reference.rst).

```{toctree}
:caption: User guide
:maxdepth: 1

run
jsettlers-walkthrough
architecture
adapters
agents
```

```{toctree}
:caption: Research
:maxdepth: 1

experiments
method
```

```{toctree}
:caption: Reference
:maxdepth: 1

reference
archive
```
