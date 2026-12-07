# Quickstart

Run a Catan game in the terminal, or take a seat against three bots in your browser. Both start from a checkout of [Colonist RL](https://github.com/charlestang06/colonist-rl).

## Simulate one game

Install Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). From the repository root, run:

```sh
uv sync --locked
uv run colonist-rl simulate --games 1
```

The command plays one automated game and prints a JSON summary. Look for `games: 1` and `resolved_games: 1` to confirm that the game reached a winner. The `candidate` field names the bot in the seat being measured, and `wins` tells you whether that seat won. If `unresolved_games` is nonzero, the game stopped before a winner was recorded.

On the default branch, all four seats use the [individualized price ladder (V10)](v10.md). One game checks that the simulator runs. A [matched comparison](method.md#compare-two-policies) uses the same board and seat assignments for both bots.

## Play against the agent

Install a JDK (Java Development Kit) version 11 or newer and make sure `java` and `javac` are on your path. From the repository root, run:

```sh
./integrations/jsettlers/play.sh
```

On its first run, the launcher downloads and verifies the JSettlers game engine. In the browser at [localhost:8765](http://127.0.0.1:8765/), enter your name and select **Play vs bots**. The default Practice opponents also use the [individualized ladder](v10.md). Follow the [illustrated walkthrough](jsettlers-walkthrough.md) to place your first pieces and make a trade.

### Play V12 on Apple Silicon

For desktop play with a compact model that searches possible moves, see [install and run Compact256](v12.md#run-compact256-on-apple-silicon). That setup uses a separate native runtime and model package.

## Reproduce a research comparison

Start with [the research runner walkthrough](method.md#from-manifest-to-result). It explains which settings to freeze, how to run the comparison, and how to read the output.

## Follow the entry points

Use the [repository map](repository.md) to trace a bot decision, a browser action, or a study into the source.

## Find a CLI command

Run `uv run colonist-rl --help` to see the available commands. The [CLI task list](repository.md#find-a-cli-command) has examples for inspecting a board or exporting a player's view.
