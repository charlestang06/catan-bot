# Research entry points

| Work | Entry point |
| --- | --- |
| New full-game policy comparison on the production V9 market | [Shared research runner](../docs/v9-research.md) |
| A local game against a policy, or a quick simulator check | [Simulator guide](../website/run.md) |
| Training, imitation, or checkpoint studies | [Experiment CLI](../src/catan_bot/experiment_cli.py) and the study protocol |
| Reproducing a published experiment | [Experiment index](../website/experiments.md) and the exact revision and commands in its protocol |
| Replaying Compact256's experimental buyer or restoring its full-game evaluator | [Scored buyer source and receipts](scored-buyer/README.md) |
| Comparing the live Colonist V13 and V13.1 strategies | [Replay checks and paired boards](v13_1/README.md) |
| Retrieving generated journals and replay bundles | [Historical evidence archive](archives.md) |
| Running the original engine for frozen replay checks | [Historical test lane](../docs/testing.md#historical-checks) |

Start new V9 comparisons with `python -m catan_bot.v9_research` and a frozen manifest. The shared runner uses the production evaluator, three-offer market, and content-addressed results cache. Historical commands under `tools/`, `scripts/`, and `docs/experiments/` retain their own rules, inputs, and seed bindings. Source manifests can reference these modules even when the current CLI has no command for them.
