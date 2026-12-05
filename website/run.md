# Run it on your machine

Simulate a match, play in JSettlers2, or set up a reproducible policy comparison.

## Simulate four-player games

From the repository root with Python 3.11+ and uv installed:

```sh
uv sync --extra dev
uv run colonist-rl simulate --games 4
uv run colonist-rl simulate --candidate v10-ladder --baseline v10 --games 4
```

Use a release checkout for the published V10 commands. [Repository quickstart](https://github.com/charlestang06/colonist-rl) · [V10 release](https://github.com/charlestang06/colonist-rl/releases/tag/v10.0.0)

## Take a seat against three bots

```sh
./integrations/jsettlers/play.sh
```

Choose **Play vs bots** in the browser. Pass `--desktop` before a policy flag to use desktop Practice. The default uses the individualized V10 ladder. Select `--v10-ladder` for the released plain ladder or `--v10-ladder-forecast` to try the hand-forecast variant. Follow the integration guide for Java and local installation details. [JSettlers2 guide](https://github.com/charlestang06/colonist-rl/blob/main/integrations/jsettlers/README.md)

The site replays recorded decisions. The local Python simulator and JSettlers integration run the actual players.

## Compare a change

Start with the [V9 research runner guide](https://github.com/charlestang06/colonist-rl/blob/main/docs/v9-research.md) and freeze a manifest with the baseline, candidate, opponents, boards and step limit. Keep development and confirmation boards disjoint. Freeze policy sources, checkpoint identities and promotion criteria before confirmation.

```sh
uv run python -m colonist_rl.v9_research \
  --manifest runs/my-study.json --output runs/my-study \
  --cache runs/research-cache --workers 4
```

Use the same cache to reuse compatible four-seat results. Extend the shared runner and add a focused integration test when introducing a V9 research arm. Calculate uncertainty separately from the runner's descriptive paired counts. Use archived runners to reproduce their original rules and seeds. [Experiment quickstart](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiment-quickstart.md)

## Find the code

| Area | Repository location |
|---|---|
| Observation and actions | [Contracts](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/contracts.py) |
| Engine and market | [Simulator](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/simulator.py), [dynamic market](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/dynamic_market.py) |
| V9 decisions | [Planner](https://github.com/charlestang06/colonist-rl/tree/main/src/colonist_rl/planner), [match evaluation](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/v9_matches.py) |
| Training | [PPO](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/training.py), [graph policy training](https://github.com/charlestang06/colonist-rl/blob/main/src/colonist_rl/e2e_game.py) |
| Integrations | [JSettlers2](https://github.com/charlestang06/colonist-rl/tree/main/integrations/jsettlers), [adapter boundaries](https://github.com/charlestang06/colonist-rl/blob/main/docs/adapters.md) |
| Data and reproduction | [Datasets](https://github.com/charlestang06/colonist-rl/tree/main/datasets), [experiments](https://github.com/charlestang06/colonist-rl/tree/main/docs/experiments) |
