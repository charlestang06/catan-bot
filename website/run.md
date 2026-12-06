# Quickstart

## Simulate one game

Install Python 3.11+ and uv. Clone the repository and run these commands from its root.

```sh
uv sync --extra dev
uv run colonist-rl simulate --games 1
```

The command prints a JSON evaluation summary with game counts and policy results. Choose the focal player and baseline explicitly for a small comparison.

```sh
uv run colonist-rl simulate --candidate v10-ladder --baseline v10 --games 4
```

[Repository and simulator setup](https://github.com/charlestang06/colonist-rl)

## Play against the agent

1. Run `./integrations/jsettlers/play.sh` from the repository root.
2. Choose **Play vs bots** in the browser.
3. To use the released plain ladder, run `./integrations/jsettlers/play.sh --v10-ladder`.

The default on `main` is the individualized ladder. Pass `--desktop` before a policy flag for the desktop client. {repo}`JSettlers2 requirements and options <integrations/jsettlers/README.md>`

See the [illustrated walkthrough](jsettlers-walkthrough.md) for opening placement and trade confirmation.

### Play V12 on Apple Silicon

Use an Apple Silicon Mac and an authorized copy of the Compact256 package. The package provides the model, native worker, and runtime. Set `COLONIST_COMPACT256_PACKAGE` to its directory and verify the files from the repository root.

```sh
export COLONIST_COMPACT256_PACKAGE="COMPACT256_DIRECTORY"
uv run colonist-rl v12 --verify
```

Replace `COMPACT256_DIRECTORY` with the absolute path to the installed package. A successful check prints the package identity and the 256-visit search budget.

To play against three V12 bots, install the [JSettlers prerequisites](jsettlers-walkthrough.md) and start desktop Practice.

```sh
./integrations/jsettlers/play.sh --v12
```

For a headless startup check, run `./integrations/jsettlers/play.sh --v12 --smoke`. The check verifies the package and waits for all three robots to connect.

To run V12 in the focal seat of a simulated game, use the simulator.

```sh
uv run colonist-rl simulate --candidate v12 --baseline v9-discard-value --games 1
```

See the [V12 architecture](v12.md) for the search and the differences between Practice and the simulator.

## Reproduce a research comparison

1. Prepare a manifest using the {repo}`research runner guide <docs/v9-research.md>`.
2. Run the comparison and keep the cache for compatible future runs.

```sh
PYTHONHASHSEED=917406 uv run python -m colonist_rl.v9_research \
  --manifest runs/my-study.json --output runs/my-study \
  --cache runs/research-cache --workers 4
```

See [Evaluation and training](method.md) for how to interpret the output.

## Follow the entry points

| Command | Implementation and setup |
| --- | --- |
| `uv run colonist-rl simulate` | {repo}`Python CLI <src/colonist_rl/cli.py::main>` · {repo}`project setup <README.md>` |
| `./integrations/jsettlers/play.sh` | {repo}`Practice launcher <integrations/jsettlers/play.sh>` · {repo}`browser gateway README <integrations/jsettlers/web/README.md>` |
| `python -m colonist_rl.v9_research` | {repo}`research CLI <src/colonist_rl/v9_research.py::main>` · [manifest and results](method.md#from-manifest-to-result) |

## Find a CLI command

Run `uv run colonist-rl --help` to list commands. Add `--help` after a command for its flags and defaults.

| Task | Command |
| --- | --- |
| Inspect board size and topology | `uv run colonist-rl board --players 4 --seed 0` |
| Export a simulator seat's observation | `uv run colonist-rl export --seed 0 --output observation.json` |
| Read a verified screenshot and annotation | `uv run colonist-rl capture --help` |
| Price a purchase decision for a legal settlement site | `uv run colonist-rl price-wait --help` |
| Train or evaluate a recurrent checkpoint | `uv run colonist-rl train --help` or `uv run colonist-rl evaluate --help` |
| Train or evaluate an end-to-end graph checkpoint | `uv run colonist-rl e2e-train --help` or `uv run colonist-rl e2e-evaluate --help` |
| Inspect the bounded learning-pilot options | `uv run colonist-rl experiment --help` |
