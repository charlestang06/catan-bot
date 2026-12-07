# Find your way around the repository

Use this map when you want to change the bot, reproduce a study, or trace a game action back to the code.

| If you want to… | Start with | Where to look in the checkout |
| --- | --- | --- |
| Run a game or inspect a board | [Quickstart](run.md) | `src/colonist_rl/cli.py` defines commands. `simulator.py` runs the game. |
| Change a playing decision | [How a turn works](architecture.md) and [Agent versions](agents.md) | `src/colonist_rl/planner/` contains playing policies. Start with `v9.py` for V9's decision routing. |
| Change a player trade | [V9 trading](v9.md) and the [Python API](reference.rst) | `dynamic_trade_policy.py` chooses offers, `dynamic_market.py` handles offers and replies, and `dynamic_play.py` runs the trade loop. These modules live in `src/colonist_rl/`. |
| Change the browser game | [JSettlers walkthrough](jsettlers-walkthrough.md) and [Adapter guide](adapters.md) | `integrations/jsettlers/web/public/` draws the board and trade controls. Java handles the live game connection. `src/colonist_rl/adapters/jsettlers.py` maps seat state for Python. |
| Work with captures or external opponents | [Adapter guide](adapters.md) | `src/colonist_rl/adapters/` contains capture, Colonist, and simulator bridges. `integrations/` contains the external implementations and launchers. |
| Train or compare policies | [Evaluation and training](method.md) | `training.py` and `e2e_training.py` are separate training paths. `v9_research.py` runs frozen matched panels under the production market. |
| Find data or reproduce a report | [Research archive](archive.md) and [Experiment results](experiments.md) | `datasets/` describes data provenance. `docs/experiments/` holds protocols and evidence. `tools/` and `scripts/` hold study-specific code. Use the {repo}`research entry points <research/README.md>` to find the right runner or restore an evidence bundle. |
| Change the docs site | [Sphinx build instructions](repository-pages/website/README.rst) | `website/` contains the curated guides and build configuration. `.github/workflows/pages.yml` builds the site. |

## Verify a local change

From the repo root, run `uv sync --extra dev`. Then choose tests that exercise the boundary you changed.

| Change | Test command |
| --- | --- |
| Simulator market | `uv run pytest -q tests/test_dynamic_market.py` |
| JSettlers Practice | `uv run pytest -q tests/test_jsettlers_practice.py` |
| Matched evaluation | `uv run pytest -q tests/test_v9_research.py` |
| Fixed-board and replay behavior | `uv run pytest -q -m gameplay` |

Read the integration's prerequisites before running native tests. The [research guide](method.md) explains how to follow a passing test with a matched-game comparison.

## How much does the site cover?

The guides explain how to play, how the policies make decisions, and how to evaluate changes. The API reference covers the shared observation, board, and market contracts. For individual training components, policy variants, and study tools, use the applicable protocol and source file.

The archive renders tracked Markdown from `docs/`, `datasets/`, `integrations/`, and `research/`, plus the project README and third-party notices. In-progress local files, generated run outputs, and scripts without a companion guide are found through the checkout.
