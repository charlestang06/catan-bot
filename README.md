# colonist-rl

A public-information Catan player. Run four-player games locally, play against the planner in JSettlers2, or compare a policy change on matched boards.

## Run

Requires Python 3.11+. From the repository root:

```sh
uv sync --extra dev
uv run colonist-rl simulate --games 4
uv run pytest -q
```

For an offline match against three dynamic V9 opponents, run `./integrations/jsettlers/play.sh` and choose **Practice**. Select `--human-trained` for tournament-trained opponents or `--v8` for the earlier planner. [JSettlers2 setup](integrations/jsettlers/README.md)

## Current planner

The default **V9** forecasts robber placement and victim choices, uses a neural model to value purchases and incoming trades, and negotiates with multiple opponents. It can trade again after a deal or build in the same turn. Run `uv run colonist-rl simulate --games 1` for a simulator game or `./integrations/jsettlers/play.sh` for desktop Practice. [Planner and trading comparisons](docs/experiments/v9-planner-release/README.md)

`--candidate v9-dynamic-control` selects the previous dynamic V9. For one offer to one player per turn, select `v9-directed` (the V8 study control), `v9-robber`, `v9-neural-value`, or `v9-robber-neural-value`. The last option uses the same robber and economic decisions as the default with that single-offer budget. Each can occupy the focal seat or an opponent seat. [Match commands and results](docs/experiments/v9-planner-release/README.md)

The V8 planner experiments remain available with `--candidate planner`. In fourth seat, reversing the two setup placements raised road-funded starts from 21 to 127 in 256 matched games. Both versions won 74. Use `--no-fourth-seat-road-grant` with that candidate for the previous ordering.

Optional experiments include `--rival-purchases` for predicting the next rival purchase and `--waiting-cost` for pricing a development card before settling. [Rival purchases](docs/experiments/v8-rival-purchase/README.md) · [Waiting-cost example and results](docs/experiments/waiting-cost-pricer/README.md)

## V9 architecture

V9 observes the board and its own cards. A graph neural network ranks opening settlement sites, a robber forecast compares tile and victim combinations over 36 sampled futures, and a neural economic model values purchases and incoming trades. A limited simulation compares spending decisions. On its own turn the negotiation policy compares trading toward a purchase with holding cards or using a port. Proven winning sequences take priority. [Playing policy](src/colonist_rl/planner/v9_robber_neural_value.py) · [Negotiation policy](src/colonist_rl/dynamic_trade_policy.py)

```mermaid
flowchart TD
    OBS["Player observation<br/>Public board, own hand, legal actions,<br/>public events and opponent beliefs"]
    OBS --> BASE["Tactical planner<br/>Road destinations • Purchase funding<br/>Development-card tactics • Winning sequences"]
    BASE --> MARKET["Trade evaluator<br/>Value exchanges and predict acceptance"]
    MARKET --> ROUTE{"Decision type"}

    ROUTE -->|Opening settlement| OPEN["Graph neural network<br/>Rank legal settlement sites"]
    OPEN --> ACTION["Execute one legal action"]
    ROUTE -->|Move robber| ROBBER["Compare legal tiles and victims<br/>across 36 sampled futures"]
    ROBBER --> ACTION

    ROUTE -->|Incoming trade| TRADE["Learned economic comparison<br/>Our benefit versus proposer benefit<br/>Veto trades that enable a proven win"]
    TRADE --> ACTION
    ROUTE -->|Own-turn offer| OUT["Dynamic negotiation<br/>Choose a price and invite one or more opponents"]
    OUT -->|Settle or replan| OBS

    ROUTE -->|Ordinary spending| PROOF{"Proven winning<br/>sequence available?"}
    PROOF -->|Yes| KEEP["Preserve winning action"]
    KEEP --> ACTION
    PROOF -->|No| VALUE["Learned economic ranker<br/>Compare city, settlement, road,<br/>development card, bank trade and saving"]
    VALUE --> SEARCH["Bounded future search<br/>Compare eligible actions using<br/>12 shared futures × 5 own turns"]
    SEARCH --> ARB["Final arbitration<br/>Override only when improvement<br/>exceeds the required margin"]
    ARB --> ACTION

    ROUTE -->|Other decisions| FALLBACK["Use tactical planner's action"]
    FALLBACK --> ACTION
    ACTION --> ENV["Game engine<br/>Validate and apply action"]
    ENV -->|Updated observation| OBS

    OW["Trained opening weights"] -.-> OPEN
    EW["Economic weights learned<br/>from eventual game winners"] -.-> VALUE
    EW -.-> TRADE
```

For spending decisions that reach simulation, the path is **observe → propose → value alternatives → simulate → compare → act**. Alternatives face the same sampled future dice and development cards so their outcomes can be compared. The player changes its proposed action only when the estimated advantage exceeds a margin. After executing one action, it observes the updated game and evaluates again.

### Dynamic trading

The default player can submit up to three offers, ask for or pay up to two cards at a time, and invite one, two, or all three opponents. Each accepted offer exchanges cards with exactly one partner. The player sees its new hand and can trade with someone else before it builds.

With the previous V9 planner, dynamic trading won **186 games (36.33%)** on 512 matched four-player boards versus **160 (31.25%)** with single offers. The gain was **5.08 percentage points** (paired 95% interval **+0.39 to +9.77**). It completed multiple trades on 744 turns. The biggest win gain came against tournament-trained opponents. Against three released V9 opponents it won 44 of 128 versus 43. A further 768 games compared repeat offers, wider invitations and two-card requests. [Full results and win-rate figure](docs/experiments/dynamic-market-arena/README.md)

```mermaid
flowchart TD
    V["Own hand, public board and legal moves"] --> G{"Take a proven win?"}
    G -->|Yes| A["Play the winning action"]
    G -->|No| P["Compare prices for a road, settlement, city or development card<br/>against holding cards or using a port"]
    P -->|Trade is worthwhile and budget remains| Q["Send one price to selected opponents"]
    Q --> R["Each invited player checks its own hand and replies"]
    R -->|No deal| U["Record explicit refusals"]
    R -->|Deal| S["Settle once with a willing partner<br/>Update both hands"]
    U --> V
    S --> V
    P -->|Act now| B["Build, buy, bank, play a card or end the turn"]
    B -->|Still acting| V
```

Play a simulated game with `uv run colonist-rl simulate --games 1`, or play against three dynamic traders in desktop Practice with `./integrations/jsettlers/play.sh`. JSettlers settles the first legal acceptance. In the simulator, you can also let the proposer choose among willing partners. [Simulator options](docs/experiments/dynamic-trading/PLAY.md)

## Evaluate a planner change

New V9 comparisons use the [shared V9 research harness](docs/v9-research.md),
with frozen manifests, parallel resumable board blocks, and reusable baselines.
Extend that runner for new V9 policies; use archived arenas to reproduce their
original studies.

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
