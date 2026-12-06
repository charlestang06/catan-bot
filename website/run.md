# Quickstart

## Simulate one game

Install Python 3.11+ and uv. Clone the repository and run these commands from its root.

```sh
uv sync --extra dev
uv run colonist-rl simulate --games 1
```

A game uses the project's default policy settings. For a small comparison, choose the focal player and baseline explicitly.

```sh
uv run colonist-rl simulate --candidate v10-ladder --baseline v10 --games 4
```

[Repository and simulator setup](https://github.com/charlestang06/colonist-rl)

## Play against the agent

1. Run `./integrations/jsettlers/play.sh` from the repository root.
2. Choose **Play vs bots** in the browser.
3. To use the released plain ladder, run `./integrations/jsettlers/play.sh --v10-ladder`.

The default on `main` is the individualized ladder. Pass `--desktop` before a policy flag for the desktop client. [JSettlers2 requirements and options](https://github.com/charlestang06/colonist-rl/blob/main/integrations/jsettlers/README.md)

See the [illustrated walkthrough](jsettlers-walkthrough.md) for opening placement and trade confirmation.

## Reproduce a research comparison

1. Prepare a manifest using the [research runner guide](https://github.com/charlestang06/colonist-rl/blob/main/docs/v9-research.md).
2. Run the comparison and keep the cache for compatible future runs.

```sh
PYTHONHASHSEED=917406 uv run python -m colonist_rl.v9_research \
  --manifest runs/my-study.json --output runs/my-study \
  --cache runs/research-cache --workers 4
```

See [Evaluation and training](method.md) for how to interpret the output.
