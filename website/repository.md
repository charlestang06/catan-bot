# Find your way around the repository

Start with the part of the game you want to change. The [turn guide](architecture.md) follows a decision from the referee through the bot and back.

| If you want to… | Start with |
| --- | --- |
| Run a game or inspect its options | [Quickstart](run.md), then the {repo}`command-line entry point <src/colonist_rl/cli.py::main>` and {repo}`simulator <src/colonist_rl/simulator.py>`. |
| Change where a bot builds or what it buys | [Agent versions](agents.md) to find which bot handles the decision, then the {repo}`planner package <src/colonist_rl/planner>`. |
| Change prices or offers | [The price ladder](v10.md) for an example policy, plus the {repo}`trade-policy code <src/colonist_rl/dynamic_trade_policy.py>` and {repo}`market code <src/colonist_rl/dynamic_market.py>`. |
| Change a browser game or connect a new bot | [Environment adapters](adapters.md) for the host boundary and source for each integration. |
| Train a model or compare playing strength | [Evaluation and training](method.md), then the {repo}`research runner <src/colonist_rl/v9_research.py::main>` and {repo}`manifest guide <docs/v9-research.md>`. |
| Find recorded games or restore an experiment | [Experiment results](experiments.md), the {repo}`dataset guide <datasets/README.md>`, or the {repo}`reproduction guide <research/README.md>`. |
| Edit the documentation | [Sphinx build instructions](repository-pages/website/README.rst). The curated pages and site configuration are in `website/`. |

## Find a CLI command

Use `uv run colonist-rl --help` to see the command list. Add `--help` after a command to see its flags.

| Task | Command |
| --- | --- |
| Inspect the hexes and connections on a seeded board | `uv run colonist-rl board --players 4 --seed 0` |
| Save a simulator seat's observation | `uv run colonist-rl export --seed 0 --output observation.json` |
| Read a verified screenshot and annotation | `uv run colonist-rl capture --help` |
| Inspect the training and comparison options | `uv run colonist-rl train --help` or `uv run colonist-rl evaluate --help` |
| Find simulator-supported policy selectors | `uv run colonist-rl simulate --help` |

Use the [research runner workflow](method.md#from-manifest-to-result) when you need a versioned record of a comparison.

## Verify a local change

Install the development tools with `uv sync --locked --extra dev`. Pick tests for the part you changed.

| Change | Test command |
| --- | --- |
| Simulator market | `uv run pytest -q tests/test_dynamic_market.py` |
| JSettlers Practice | `uv run pytest -q tests/test_jsettlers_practice.py` |
| Matched evaluation | `uv run pytest -q tests/test_v9_research.py` |
| Fixed-board and replay behavior | `uv run pytest -q -m gameplay` |

Check the integration's setup guide before running native tests. After checking that a policy change behaves as intended, use [matched games](method.md#compare-two-policies) to measure its effect on wins.

## How much does the site cover?

The [Python API](reference.rst) documents the shared board, observation, action, and market interfaces. The [research archive](archive.md) publishes tracked guides, protocols, and reports from the repository. Study reports include the detailed results and reproduction instructions for their own setup.
