# Catan Bot

Catan Bot plays four-player Catan and includes a simulator. Run a game locally, take a seat against three bots, or test how a change to building or trading affects wins.

## Run a game

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the repository root, run:

```sh
uv sync --locked
uv run catan-bot simulate --games 1
```

The simulator prints a JSON summary. The [Quickstart](https://charlestang06.github.io/catan-bot/run/) explains the output and how to play in the browser.

The Python package is `catan_bot`. Existing `colonist_rl` imports and the `colonist-rl` command still work.

## Work on the bot

- [Follow a trade from the bot's view to the next build](https://charlestang06.github.io/catan-bot/architecture/).
- [Choose a bot or release by what it does](https://charlestang06.github.io/catan-bot/agents/).
- [Find the code and tests for a change](https://charlestang06.github.io/catan-bot/repository/).
- [Compare two policies on matched boards](https://charlestang06.github.io/catan-bot/method/).

### V9 architecture

The [learned scores and lookahead guide](https://charlestang06.github.io/catan-bot/v9/) covers how V9 compares purchases, trades, and moves.

## Evaluate a planner change

For new V9 full-game comparisons, use the [shared research runner](docs/v9-research.md) with a frozen manifest and a reusable results cache. Find original studies in the [experiment index](docs/experiments/README.md) and data in the [dataset guide](datasets/README.md).

[Documentation home](https://charlestang06.github.io/catan-bot/) · [License](LICENSE) · [Third-party software](THIRD_PARTY.md)
