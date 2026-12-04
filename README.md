# colonist-rl

A public-information Catan player for simulator and Colonist adapters.

The project evaluates economic and tactical planning against reproducible
simulator opponents. The adapter work verifies how to observe and execute
those same decisions in Colonist.

- [Research roadmap](docs/agent-research-roadmap.md) and [working player](docs/working-player-card.md)
- [Experiment quickstart](docs/experiment-quickstart.md), [results overview](docs/experiments/README.md) and [decision log](docs/experiments/DECISION-LOG.md)
- [HexN reproduction](docs/experiments/hexn-reproduction/README.md), [four-player architecture](docs/experiments/hexn-reproduction/ARCHITECTURE.md) and [trained settlement opener](docs/experiments/hexn-reproduction/OPENING-REPAIR.md)
- [Human replay datasets](datasets/README.md) and [trade and spending model results](docs/experiments/trade-scorer-replay/RESULT.md)
- [Adapter boundaries](docs/adapters.md) and [Colonist controls](docs/colonist-controls.md)


The default planner uses the fourth seat's consecutive setup placements to collect
wood and brick when reversing its two chosen settlements and attached roads
funds a road. In 256 matched fourth-seat games this increased road-funded starts
from 21 to 127. Both versions won 74 games. Use `--no-fourth-seat-road-grant`
with `simulate` or `evaluate`, or `PlannerPolicy(fourth_seat_road_grant=False)`,
to use the previous ordering.

## Run

Requires Python 3.11+; development was verified with Python 3.13 on macOS.

```sh
uv sync --extra dev
uv run colonist-rl board --players 6
uv run colonist-rl simulate --games 4
uv run colonist-rl simulate --candidate planner --planner-trades --games 4
uv run colonist-rl train --updates 10 --rollout 64 --warmstart-decisions 256
uv run colonist-rl evaluate --checkpoint checkpoints/latest.pt --games 16 --compare-rejection
uv run pytest -q
```

The default four-player planner, `public-planner-v8`, chooses opening roads with
a settlement site in mind. It considers the other starting settlement and the
expansion routes that each road leaves available. During play it compares
routes to specific legal sites, remembers which edges are still needed,
and revisits the plan when the board or its hand changes. A connected
destination can guide the next settlement purchase. Certain wins and funded
scoring sequences take priority.
[Matched games and destination tracking](docs/experiments/destination-policy-promotion-2026-12-03/RESULT.md)

At seven to nine points v8 also checks whether Road Building can win this turn.
It can claim Longest Road before rolling, or use the free roads and an affordable
purchase after rolling. For a paid road toward a named settlement, an optional
forecast estimates arrival within two or eleven own turns.
[Finishing replays](docs/experiments/v7-improvements/finish/README.md) · [Settlement arrival and matched games](docs/experiments/v7-improvements/README.md)

An experimental planner uses public hands, ports and road connections to forecast
the rival’s next purchase after a proposed road or domestic exchange. It compares
named settlement sites and refreshes their routes as the board changes. Run
`uv run colonist-rl simulate --candidate planner --rival-purchases --games 4`
or instantiate `colonist_rl.planner.RivalResponsePlanner()`.
[Paired games and replay examples](docs/experiments/v8-rival-purchase/README.md)

To price buying a development card before settling a specific vertex, run this
command on an archived four-player observation. It compares the two purchase
orders in expected victory points over this turn and the next two own turns.

```sh
uv run colonist-rl price-wait --observation docs/experiments/waiting-cost-pricer/site-49.json --site 49
```

The JSON quote reports `margin` as card-first minus settlement-first expected
points. It also gives the expected resources lost in wood, brick, sheep, wheat
and ore order, the value of immediate port access, and the chance of claiming
that exact site by the second turn. To play the experiment, use
`PlannerPolicy(waiting_cost=True)` or
`uv run colonist-rl simulate --candidate planner --waiting-cost --games 4`.
Once per game, at two to six VP, it prices the first stock settlement that competes
with a legal card purchase when all rivals have at most eight visible VP. A
certain win takes priority. The planner retains its existing route memory when
it buys the card. Each game's `waiting_cost_decision` records the target, choice
and quote. [Game results and worked prices](docs/experiments/waiting-cost-pricer/README.md)

Use `PlannerPolicy(road_building_finish=False)` to play v7 or
`PlannerPolicy(destination_planning=False)` to play v6.
`PlannerPolicy(funding=False)` selects v5, and
`PlannerPolicy(draft_opening=False)` selects v4.
[Matched results and release verification](docs/experiments/funding-default/README.md)

V8 first prices trades that complete cities or settlements. If it passes, its learned
scorer can price a road or development purchase and choose whom to ask.
It keeps its hand when it can prove a win this turn. Use `--planner-pricing protected`
to restrict offers to the earlier city and settlement rule.
[Planner trading](docs/trades.md#priced-planner-offers) · [V7 full-game results](docs/experiments/v7-trade-promotion/RESULT.md) · [V8 performance on 256 fresh boards](docs/experiments/v8-pricing-at-scale/README.md)

The `train` CLI is available experimental PPO infrastructure; sustained PPO is
deferred in the research roadmap. It uses a small graph encoder and GRU with
separate normal/forced/setup heads and an incoming accept/reject head. Legal
candidates reference graph targets,
so the network also accepts six-player/30-tile representation fixtures. The
simulator currently rejects six-player games explicitly; larger-board rules
and full six-player training are a subsequent milestone.

### Play through JSettlers2

Run `./integrations/jsettlers/play.sh --human-trained` and choose **Practice**
to play the classic board offline against opponents trained on tournament decisions.
Use `./integrations/jsettlers/play.sh` for standard V8 opponents. See the
[JSettlers2 setup guide](integrations/jsettlers/README.md).

## Gameplay validation

```sh
uv run --locked --extra dev pytest -q -m gameplay
```

This suite runs the experiment CLI with its default simulator on one fixed
board across all four seats for the public planner and a heuristic control.
A capped run checks how unresolved games are reported. Two corrected-engine
replays check that the solver turns recorded losses into same-turn wins,
including the exact trade and build sequence. The replay walks each legal
menu and checks card conservation after every action.
[Scenario provenance](docs/experiments/catan-follow-up-wave-2026-12-02/RESULT.md#decisions-worth-replaying)

### Experiment workflow for planner changes

Every change to the planner or its decision-making needs an experiment
before it becomes the default. Follow the
[experiment quickstart](docs/experiment-quickstart.md).

1. State what should improve and freeze the baseline, evaluation boards,
   and success criteria before examining results.
2. Run a smoke test, then compare the change with the current planner on
   fresh paired games. Match boards, seats, opponents, and chance streams.
3. Report paired wins, uncertainty, decision latency, and a few exact
   changed decisions. For a speed-only change, verify action and trace
   parity and measure wall time on the same workload.
4. Save the configuration and results. Keep the current default when the
   evidence is inconclusive or the change misses its success criteria.

## Learning guidance

The examples below describe available experimental PPO infrastructure, not the
next research experiment. Decision diagnosis and targeted repairs come first;
new outcome-value work needs a distinct decision hypothesis. Imitation remains
available when sound relevant targets support it.

The optional imitation warm start learns legal moves from a production-aware
heuristic teacher. Set `--warmstart-decisions 0` to compare training from scratch.
Teacher moves are supervised examples, never substituted into PPO trajectories.
The existing optional PPO trainer learns from sampled decisions against random and heuristic
opponents. `--historical-opponents` adds up to three frozen policy snapshots;
`--opponent-checkpoint FILE` supplies existing frozen policies.

Reward is terminal win=1, loss=0 plus `0.2 * (next_potential - potential)`, with
discount=1 and potential=own-known-VP/winning-threshold. True terminal potential
is zero. Gains and losses outside the learner's turn accumulate until its next
decision. Collection limits bootstrap instead of turning into losses.

```sh
uv run colonist-rl train --updates 100 --rollout 128 --historical-opponents
uv run colonist-rl train --resume checkpoints/latest.pt --updates 10
uv run colonist-rl evaluate --checkpoint checkpoints/latest.pt --games 1000 --output runs/evaluation.json
```

Checkpoints save model, optimizer, schema, and Python/Torch RNG state. Resuming
starts a fresh match; it does not promise bitwise continuation of simulator
state. Evaluation uses held-out seeds and rotates the tested policy through
four seats on each board. Short smoke runs establish functionality, not strength.

## Information and trade boundaries

Our policies, teachers, search and trade plug-ins receive only immutable public
`Observation` records. Exact
resource updates enter an event ledger; hidden steals/discards maintain joint
beliefs. Approximate particle agreement never certifies exact knowledge. Exact
bank quantities default to unknown unless the capture source establishes their
visibility. Backend objects and hidden development cards stay outside our models.

The separately isolated, evaluation-only native VF/AB gateway is integrated and
has passed a real-engine engineering seam. Native references use privileged state
with disclosed discard/trade shims and independent planning RNG. Small exposed-board
reference profiles are recorded, while broader candidate comparisons remain
pending. Their state never enters learner or teacher inputs. This asymmetric
benchmark does not establish equal-information superiority.
See the [native benchmark milestone](docs/agent-research-roadmap.md#milestone-3-exceed-stronger-opponents-reproducibly).

The learner cannot initiate or counter player trades in v1. It can respond to
incoming offers, and bank/port trades remain ordinary actions. Scripted opponents
propose offers to produce response-training experience. Independent generator
and critic protocols support bounded candidates, deterministic validation,
timeouts, stale-observation rejection and decline/no-offer fallbacks. The trade
critic is distinct from PPO's value head. See [trade interfaces](docs/trades.md).

## Backends and deployment

The backend is pinned to Catanatron Git commit
`82aae93ab1f7c267218be0566df573ce477ec3d8` (distribution version `3.3.0`),
installed from the repository root without its gym extra. Runtime and artifact
identity is `3.3.0+git.82aae93ab1f7c267218be0566df573ce477ec3d8`, verified against
PEP 610 Git provenance. The adapter explicitly uses `official_spiral` number
placement and backend seed `user_seed + 1`; this is a new engine/data cohort,
so legacy `3.2.1` seed labels and metrics are not comparable. Native development
timing and free roads are used alongside wrapper atomic domestic trades; native
trade negotiation is unsupported. See [engine migration](docs/engine-migration.md)
for compatibility and runtime-transition details.

Offline capture ingestion and coordinate calibration share the observation
schema. Live Colonist integration requires verified extraction and an explicitly
authorized transport. No live game is accessed by installation or training.
The optional [Playwright transport](docs/browser.md) is available as a separate
experimental module. A manual guest-bot walkthrough completed a 10-point victory;
the [control reference](docs/colonist-controls.md) records tested gestures, dialogs,
log evidence, screenshots, and remaining checks. Autonomous policy-to-UI execution
still needs staged confirmations and pending-trade handling.
The current reader recognizes verified annotated screenshots by image hash;
it does not automatically infer an arbitrary Colonist screenshot. See
[capture format and UI transport](docs/perception.md). Export a schema example with
`uv run colonist-rl export --output runs/observation.json`; inspect a verified
capture with `uv run colonist-rl capture --annotation capture.json --screenshot board.png`.

Environment-specific code lives under `colonist_rl.adapters`: shared capture,
serialization, and calibration modules; `colonist` browser/execution modules; and
a `physical` photo-reader entry point. Physical photos require a supplied reader
or complete verified annotation; automatic board recognition is not implemented.
Existing `colonist_rl.browser` and `colonist_rl.perception` imports remain
compatible. See [adapter boundaries](docs/adapters.md).

The [offline Colonist log reader](docs/colonist-log-reader.md) preserves ordered
text and icon labels and reports ambiguous overlaps and missing history. It does
not yet infer resource-transfer events or update the belief ledger. The
[research roadmap](docs/agent-research-roadmap.md) defines current priorities;
earlier [roadmap notes](docs/roadmap.md) remain as historical/user notes.

Colonist's [terms](https://colonist.io/terms) require authorization for service
data AI development/private API use; training here uses simulator-generated data.

The upstream engine is GPL-3.0. This project is distributed under GPL-3.0;
see LICENSE and THIRD_PARTY.md.
