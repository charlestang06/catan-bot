# colonist-rl

A public-information Catan player. Run four-player games locally, play against the planner in JSettlers2, or compare a policy change on matched boards.

## Run

Requires Python 3.11+. From the repository root:

```sh
uv sync --extra dev
uv run colonist-rl simulate --candidate planner --games 4
uv run pytest -q
```

For an offline match against tournament-trained opponents, run `./integrations/jsettlers/play.sh --human-trained` and choose **Practice**. Omit the flag to play standard v8. [JSettlers2 setup](integrations/jsettlers/README.md)

## Current planner

The four-player default, `public-planner-v8`, chooses roads toward specific settlement sites, revises the route as the board changes, and takes a proven scoring finish first. It prices city and settlement trades before using learned prices for roads and development cards. Use `--planner-pricing protected` for the earlier pricing rule. [Destination results](docs/experiments/destination-policy-promotion-2026-12-03/RESULT.md) · [Trade pricing](docs/trades.md#priced-planner-offers)

In fourth seat, the planner can reverse its two setup placements to start with a funded road. This raised road-funded starts from 21 to 127 in 256 matched games. Both versions won 74. Use `--no-fourth-seat-road-grant` with `simulate` or `evaluate` for the previous ordering.

Optional experiments include `--rival-purchases` for predicting the next rival purchase and `--waiting-cost` for pricing a development card before settling. [Rival purchases](docs/experiments/v8-rival-purchase/README.md) · [Waiting-cost example and results](docs/experiments/waiting-cost-pricer/README.md)

## Evaluate a planner change

1. Freeze the baseline, boards and success criteria. Smoke-test the change.
2. Compare on fresh games with matched boards, seats, opponents and chance streams.
3. Report paired wins, uncertainty, latency and representative changed decisions. For speed changes, measure wall time and check action and trace parity.
4. Save the configuration and results. Retain the default if the evidence is inconclusive or misses the criteria.

Run `uv run --locked --extra dev pytest -q -m gameplay` for the fixed-board and replay checks. [Experiment quickstart](docs/experiment-quickstart.md) · [Results by topic](docs/experiments/README.md) · [Decision log](docs/experiments/DECISION-LOG.md)

## Train a policy

```sh
uv run colonist-rl train --updates 10 --rollout 64 --warmstart-decisions 256
uv run colonist-rl train --resume checkpoints/latest.pt --updates 10
uv run colonist-rl evaluate --checkpoint checkpoints/latest.pt --games 16 --compare-rejection
```

The recurrent PPO learner can respond to domestic offers. Use `--warmstart-decisions 0` to train from scratch or `--historical-opponents` to include frozen opponents. Resuming restores training state and starts a fresh match. [HexN reproduction](docs/experiments/hexn-reproduction/README.md) · [Human replay datasets](datasets/README.md)

## Information and adapters

Player policies receive immutable observations. Hidden steals and discards update beliefs. The evaluation-only native VF/AB opponents have privileged state. The pinned Catanatron 3.3.0 simulator runs four-player games. Six-player board fixtures support representation tests. Legacy 3.2.1 seed results belong to a separate cohort. [Engine migration](docs/engine-migration.md) · [Native opponents](docs/native-opponents.md)

Training uses simulator-generated data. Offline capture requires verified annotations or a supplied reader. Live Colonist access requires authorization, and autonomous execution still needs staged confirmations and pending-trade handling. [Adapter boundaries](docs/adapters.md) · [Capture format](docs/perception.md) · [Colonist controls](docs/colonist-controls.md) · [Colonist terms](https://colonist.io/terms)

[Research roadmap](docs/agent-research-roadmap.md) · [Working player](docs/working-player-card.md) · [GPL-3.0 license](LICENSE) · [Third-party software](THIRD_PARTY.md)
