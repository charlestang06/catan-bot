# colonist-rl

A public-information Catan player. Run four-player games locally, play against the planner in JSettlers2, or compare a policy change on matched boards.

[Python reference and project documentation](https://charlestang06.github.io/colonist-rl/)

## State-of-the-art benchmark status

**The released V10 plain price ladder is competitive with published four-player Catan bots.** Its strongest external result was against AlphaBot. Across eight matched boards, lone V10 won 29/32 games and lone AlphaBot won 1/32, a paired gap of **+87.5 percentage points** (95% board interval +75.0 to +96.9). AlphaBot used full-state search in its native Rust referee, which has a reduced trade menu.

| Opponent | One V10 vs three opponents | One opponent vs three V10s |
| --- | ---: | ---: |
| AlphaBot, released checkpoint | **29/32** | 1/32 |
| Lanzenbrecher `aru1cjq2`, hidden search at 64 iterations | 4/8 | **5/8** |
| Dobre TPOMCP-TS-CR, reduced to 512 iterations | **8/8** | 0/8 |

All 96 games finished. The Lanzenbrecher and Dobre pilots each used two boards, and the exact PSRO4 v2 four-player checkpoints were unavailable. An overall state-of-the-art ranking remains open. These results apply to the frozen plain `v10-ladder` from the `v10.0.0` release, with the current individualized default still to be tested in these external fields. [Benchmark report, game records, and reproduction commands](docs/experiments/v10-external-benchmarks/REPORT.md)

## Experimental neural player

A frozen observation-only policy is available for direct play and paired evaluation. On two post-selection panels it gained 11.72 percentage points against V10 and trailed experimental V11 by 14.84 points. [Install and run the policy](docs/neural-policy.md) · [Paired results and limitations](docs/neural-policy-results.md)

## Run

Requires Python 3.11+. From the repository root:

```sh
uv sync --extra dev
uv run colonist-rl simulate --games 4
uv run pytest -q
```

For an offline match against three V10 opponents, run `./integrations/jsettlers/play.sh` and choose **Practice**. Select `--human-trained` for tournament-trained opponents or `--v8` for the earlier planner. [JSettlers2 setup](integrations/jsettlers/README.md)

Use `./integrations/jsettlers/play.sh --v10-joke` for a 3-vs-1 Practice game where two bots feed a single carry.

Seat Lanzenbrecher in our local simulator with `--baseline lanzenbrecher` or name it in `--opponent-lineup`. [Local install and examples](integrations/lanzenbrecher/README.md)

## V13 Compact256 scored buyer

V13.0.0 keeps V12’s native search and seller policy. At the buyer’s final decision, it can switch to V11’s choice after scoring both choices on the same two plausible hidden hands. The production simulator release includes the buyer, the frozen evaluator sources and a local replay of 385 recorded decisions. V13 won 34/112 matched development games, compared with 30/112 for V12 and 23/112 for V11. V12 remains the recommended Compact256 baseline pending the independent confirmation. [V13 release](https://github.com/charlestang06/colonist-rl/releases/tag/v13.0.0) · [Architecture, installation and results](website/v13.md)

## V12 Compact256

The native Compact256 release uses tag `v12.0.0`. Its Python integration wheel is `colonist_rl-0.2.0-py3-none-any.whl`, distributed through GitHub Releases.

Select `v12` explicitly to play the native 256-visit fair-search player in the four-seat simulator. `compact256` and `compact256-native` select the same policy. The V12 market allows three invitations per turn, clockwise replies and off-turn counteroffers. Its bank counts, completed discard bundles and submitted counteroffer terms are public.

The Python install supplies the integration and the GPL Open Seat bridge. Running the player requires Apple Silicon macOS with Metal and an authorized local copy of the exact Compact256 runtime. The runtime contains the worker, model graph, pricing readout and .NET libraries. The upstream worker and model have separate publisher terms. [Source terms](https://github.com/OfficialLahusa/Lanzenbrecher/blob/c78a3b38e5ab7506fbc8733fdfb5621e9b3ed81c/LICENSE) · [Model terms](https://huggingface.co/Lahusa/lanzenbrecher-state-value-net)

```sh
export COLONIST_COMPACT256_PACKAGE=/path/to/authorized/compact256
uv run colonist-rl v12 --verify
uv run colonist-rl simulate --candidate v12 --baseline v9-discard-value --games 4
```

If you have the exact component files separately, put them under `dotnet/`, `worker/` and `weights/` inside a local directory and run `uv run colonist-rl v12 --assemble /path/to/components`. This verifies the hashes and assembles the package at `COLONIST_COMPACT256_PACKAGE` without fetching files. [Pinned inventory](src/colonist_rl/adapters/compact_assets/manifest.json)

For an external four-seat referee that speaks Open Seat, use `uv run colonist-rl v12` as its worker command. Supply a Metal-capable budget. [V12 architecture and results](website/v12.md)

## Current planner

**V10 defaults to the individualized price ladder** in the simulator, evaluator and JSettlers Practice. Select it with `v10`. It adjusts premium offers using each opponent’s settlements and explicit refusals in the current game. Select `v10-ladder` for the plain ladder shipped in `v10.0.0`. Within three submissions per turn, it can offer one card for two, change the price or invited players after a refusal, and take V9’s direct price on the last invitation when one is available. It keeps V9’s opening, spending, robber, incoming-trade and discard policies. [V10 release](https://github.com/charlestang06/colonist-rl/releases/tag/v10.0.0) · [Price ladder implementation](src/colonist_rl/v10_market.py)

The plain ladder shipped in `v10.0.0` won **335/768 (43.6%)** versus **254/768 (33.1%)** for the pinned benchmark, `v9-discard-value`. Both policies played every seat on 192 held-out boards across three simulated opponent groups. The plain ladder gained 158 wins and lost 77 on matched seats, a **10.55 percentage-point improvement** (95% board-bootstrap interval +6.77 to +14.19). All 1,536 games finished. [Qualification criteria, field results and game records](docs/experiments/v10-strength/QUALIFICATION.md)

### What forecast hands changed

The forecast ladder estimates which cards each seller could hold from the proposing player’s observable history. It uses those estimates to price both direct offers and one-for-two offers. In a separate comparison, each policy played all four seats on the same 18 fresh boards. All 288 games finished.

| Policy | Simulator selector | Wins out of 72 | Outgoing offer p95 |
| --- | --- | ---: | ---: |
| Plain ladder | `v10-ladder` | 34 | 35.52 ms |
| Ladder with forecast hands | `v10-ladder-forecast` | 32 | 22.06 ms |
| Original pilot with forecast hands | `v10-hand-forecast` | 32 | 29.26 ms |
| Pinned V9 | `v9-discard-value` | 29 | 25.49 ms |

Offer timing is the median of each game’s 95th-percentile decision time for outgoing offers. Switching to the forecast ladder gained nine wins and lost eleven against the plain ladder (−2.78 percentage points, 95% interval −16.67 to +11.11). It missed the five-point gain required to advance. [Four-policy comparison](docs/experiments/v10-pr34-compare/REPORT.md) · [Predeclared release rule](docs/experiments/v10-pr34-compare/RELEASE-RULE.md)

Try the forecast ladder against three plain V10 opponents with `uv run colonist-rl simulate --candidate v10-ladder-forecast --baseline v10-ladder --games 4`. To play against the forecast ladder yourself, run `./integrations/jsettlers/play.sh --v10-ladder-forecast` and choose **Practice**.

### Does remembering a trading partner help?

A separate experiment used each opponent’s past settlements and explicit refusals to estimate their willingness to trade. Silence on a group offer provided no evidence about a silent player. On 60 matched bot assignments, the personalized ladder won 27 games, the plain ladder 28 and pinned V9 23. Personalization gained four wins and lost five versus the plain ladder (−1.67 percentage points, 95% interval −10.00 to +6.67). All opponents in these win-rate tests were simulated, including the tournament-trained proxy. [Personalized pricing study and game records](https://github.com/charlestang06/colonist-rl/blob/5bee08b0d229591449f304374b8248bdb6150ee3/docs/experiments/v10-opponent-ladder/REPORT.md)

In 240 recorded human replies from 23 held-out STAC games, feedback improved predictions of whether an offer would settle. Log loss (lower is better) was **0.4668** with fixed odds, **0.4612** using the proposer’s history with that recipient, and **0.4574** using the proposer’s history with everyone at the table. Only one held-out one-for-two offer had a verified proposer state, and it came before the proposer had received any feedback. The default follows the decision to prioritize adapting to human opponents. Whether that adaptation increases wins against people remains open. [Human gameplay corpus](datasets/stac-gameplay-v1/README.md)

### Other planner options

On a seven, V10 scores every hand it could keep. Select `v9-discard-search` to also search the highest-scoring hands or `v9-discard-heuristic` for the earlier one-card choices. [Discard comparison](docs/experiments/v9-discards/README.md)

Select `v10-pilot` or `v10-stock-hands` to replay the first V10 experiment. Its market-aware second settlement, contingent trading and late-game race forecast won 16/48 confirmation assignments versus 22/48 for V9. [Pilot results and game records](docs/experiments/v10/README.md)

Choose `v10-hand-forecast` for the pilot with marginal forecasts of each seller’s hand, `v10-joint-hand-forecast` for the pilot with joint forecasts across sellers, or `v9-hand-forecast` for joint forecasts with V9. The simulator accepts each name as `--candidate` or `--baseline`. Desktop Practice accepts the corresponding flag, such as `--v10-hand-forecast`. [Marginal forecast comparison](docs/experiments/v10-forecast-only/README.md) · [Joint forecast comparison](docs/experiments/opponent-hand-forecast/live/README.md)

Two simulator presets isolate the price decision. `v9-direct-price` and `v9-negotiated` use the same classic V9 planner for opening, robber moves, spending and incoming trades. The first selects the best immediate offer. The second can try a cheaper price and raise after a refusal. `v9-dynamic-control` also selects classic V9 with direct pricing. [Price comparison](docs/experiments/negotiated-pricing/README.md)

For one offer to one player per turn, select `v9-directed` (the V8 study control), `v9-robber`, `v9-neural-value`, or `v9-robber-neural-value`. The last option combines the robber forecast and neural purchase valuation with directed trading and heuristic discards. Each can occupy the focal seat or an opponent seat. [Match commands and results](docs/experiments/v9-planner-release/README.md)

The V8 planner experiments remain available with `--candidate planner`. In fourth seat, reversing the two setup placements raised road-funded starts from 21 to 127 in 256 matched games. Both versions won 74. Use `--no-fourth-seat-road-grant` with that candidate for the previous ordering.

Optional experiments include `--rival-purchases` for predicting the next rival purchase and `--waiting-cost` for pricing a development card before settling. [Rival purchases](docs/experiments/v8-rival-purchase/README.md) · [Waiting-cost example and results](docs/experiments/waiting-cost-pricer/README.md)

## V9 architecture

V9 observes the public board, its own cards and its legal moves. A graph neural network ranks opening settlements. The default player's robber forecast compares tiles and victims over 36 sampled futures. A neural economic model values purchases and incoming offers, and a limited simulation compares spending decisions. A separate trade planner uses public information to estimate what opponents can supply and compares buying from them with holding cards or using a port. A proven winning sequence takes priority. [Default playing policy](src/colonist_rl/planner/v9_discard_policy.py) · [Trade planner](src/colonist_rl/dynamic_trade_policy.py)

```mermaid
flowchart TD
    OBS["Player observation<br/>Public board, own hand, legal actions,<br/>public events and opponent beliefs"]
    OBS --> ROUTE{"Which decision is due?"}

    ROUTE -->|Opening settlement| OPEN["Graph neural network<br/>Rank legal settlement sites"]
    OPEN --> ACTION["Execute one legal action"]
    ROUTE -->|Move robber| ROBBER["Compare legal tiles and victims<br/>across 36 sampled futures"]
    ROBBER --> ACTION
    ROUTE -->|Discard| DISCARD["Score feasible retained hands<br/>Discard toward the selected hand"]
    DISCARD --> ACTION

    ROUTE -->|Incoming trade| TRADE["Neural economic comparison<br/>Our benefit versus proposer benefit<br/>Veto trades that enable a proven win"]
    TRADE --> ACTION
    ROUTE -->|Own turn after rolling| PROOF{"Proven winning<br/>sequence available?"}
    PROOF -->|Yes| KEEP["Preserve winning action"]
    KEEP --> ACTION
    PROOF -->|No| OUT["Outgoing trade planner<br/>Choose an immediate price and an audience"]
    OUT -->|Offer worthwhile and budget available| QUOTE["Invite one or more opponents<br/>Process replies and settle at most one deal"]
    QUOTE --> OBS
    OUT -->|Proceed with play| VALUE["Neural economic ranker<br/>Compare city, settlement, road,<br/>development card, bank trade and saving"]
    VALUE --> SEARCH["Bounded future search<br/>Compare eligible actions using<br/>12 shared futures × 5 own turns"]
    SEARCH --> ARB["Final arbitration<br/>Override only when improvement<br/>exceeds the required margin"]
    ARB --> ACTION

    ROUTE -->|Other decisions| FALLBACK["Tactical planner<br/>Choose a legal move for this phase"]
    FALLBACK --> ACTION
    ACTION --> ENV["Game engine<br/>Validate and apply action"]
    ENV -->|Updated observation| OBS

    OW["Trained opening weights"] -.-> OPEN
    EW["Economic weights learned<br/>from eventual game winners"] -.-> VALUE
    EW -.-> TRADE
    EW -.-> DISCARD
```

For spending decisions that reach simulation, the path is **observe → propose → value alternatives → simulate → compare → act**. Alternatives face the same sampled future dice and development cards so their outcomes can be compared. The player changes its proposed action only when the estimated advantage exceeds a margin. After executing one action, it observes the updated game and evaluates again.

### Dynamic trading

The default player can submit up to three offers, ask for or pay up to two cards at a time, and invite one, two, or all three opponents. Each accepted offer exchanges cards with exactly one partner. The player sees its new hand and can trade with someone else before it builds.

With negotiated pricing, a player whose best immediate offer pays two cards for one also considers offering just one of those cards for the same resource. It weighs the chance of acceptance, the value of keeping the extra card and the cost of using another offer after a refusal. With one offer left it uses the best immediate price. This decision runs in the outgoing trade planner. [Price decision](src/colonist_rl/negotiated_pricing.py) · [Two replayed decisions](docs/experiments/negotiated-pricing/positions/README.md)

On **512 matched boards using a frozen classic V9 release**, negotiated pricing cut 2-for-1 openers from **24.6% to 10.6%** of turns with an offer. It paid **1.19 cards per card acquired**, down from **1.25**. It won **198 games** versus **186** with direct pricing, a gain of **2.34 percentage points** (paired 95% interval **−0.59 to +5.27**). The win-rate advantage is uncertain. Desktop Practice offers the two classic players through `--negotiated-pricing` and `--dynamic-v1`. [Matched results and game records](docs/experiments/negotiated-pricing/README.md)

The earlier dynamic-trading study compared classic V9 with and without multiple offers. The dynamic player won **186 of 512 games (36.33%)** versus **160 (31.25%)** with single offers. The gain was **5.08 percentage points** (paired 95% interval **+0.39 to +9.77**). It completed multiple trades on 744 turns. The biggest win gain came against tournament-trained opponents. Against three single-offer V9 opponents it won 44 of 128 versus 43. A further 768 games compared repeat offers, wider invitations and two-card requests. [Full results and win-rate figure](docs/experiments/dynamic-market-arena/README.md)

The following diagram shows how the `v9-negotiated` player chooses its opening price.

```mermaid
flowchart TD
    V["Own hand, public board and legal moves"] --> G{"Take a proven win?"}
    G -->|Yes| A["Play the winning action"]
    G -->|No| P["Compare prices for a road, settlement, city or development card<br/>against holding cards or using a port"]
    P -->|Best direct offer pays two for one| L{"Try one card first?<br/>Allow for a refusal and any further trade"}
    L -->|Yes| C["Offer one of the two cards"]
    L -->|No| Q["Offer the direct price"]
    P -->|Other worthwhile offer| Q
    C --> R
    Q --> R["Each invited player checks its own hand and replies"]
    R -->|No deal| U["Remember the price tried and any explicit refusals"]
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
