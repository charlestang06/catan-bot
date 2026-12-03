# Learning trade prices from human Catan play

The learned trade scorer won 80 of 192 matched confirmation games. The frozen v5 scorer won 74 and a road-focused alternative won 77. Both challengers more often reproduced the terms and partner of an observed human proposal. The learned scorer's paired win difference was +3.1 percentage points, with a 95% interval from −3.6 to +9.9. The release rule required the lower bound to exceed zero, so v5 remains the default. Both challengers ship as opt-in policies with their coefficients, source hashes and replay inputs. [Protocol](protocol.json) · [Model lock](model-lock.json) · [Reproduction](REPRODUCE.md)

## What changed

- **Road to a settlement.** When v5 abstains, price one missing road resource if one legal road connects to a productive settlement site. Consider up to two outgoing cards, the legal bank alternative and the recipient's inferred ability and incentive to pay. The ordinary planner picks where to build. [Implementation](road_trade.py) · [Development decisions](development-road.json)
- **Learned partner and price.** Fit a regularized conditional choice model to the 17 representable directed offers among 20 recorded on five development boards. Its eight inputs describe payment size, build affordability, recipe progress, production, and the recipient's public position and estimated cards. When v5 abstains, consider trades that newly enable a road or development purchase beyond the legal bank alternative. The fitted model ranks these prices and recipients. The planner preserves its protected proposals, immediate-win checks and incoming-trade policy. [Implementation](learned_trade.py) · [Fitted coefficients](learned-choice.json) · [Choice-model results](LEARNED-CHOICE.md)

## Paired full games

| Focal proposer | Screen wins, 64 games | Confirmation wins, 192 games | Paired confirmation change, 95% interval | Candidate-only / v5-only wins | Proposal time, median / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen v5 | 20 | 74 (38.5%) | Reference | — | 0.20 / 2.34 ms |
| Road to a settlement | 18 | 77 (40.1%) | +1.6 pp [−4.2, +7.3] | 16 / 13 | 0.30 / 2.94 ms |
| Learned partner and price | 22 | 80 (41.7%) | +3.1 pp [−3.6, +9.9] | 29 / 23 | 0.45 / 2.35 ms |

The main comparison used 780 complete games across three arms, including 12 excluded smoke games. Both panels were run regardless of screen results. Each of the 48 confirmation boards supplied all four focal seats. The paired bootstrap resampled whole boards 20,000 times, keeping seats together. Each arm had the same opening, ordinary action and response policy. Each assignment shared the public board, clockwise lineup, dice by turn, initial development deck and theft randomness by turn and occurrence. Later purchases and different robbery targets can produce different cards. Source, setup and common-turn dice checks ran for every assignment. All 24 independently rerun arm-games matched every saved field apart from elapsed time. [Screen](gameplay/screen/summary.json) · [Confirmation](gameplay/confirmation/summary.json) · [Verification receipt](gameplay-verification.json)

Half the boards used heuristic, ore–wheat–sheep and port opponents. On the other half, a full v5 planner replaced the heuristic opponent. The specialists use the seeded heuristic for trade responses. The learned scorer won 40/96 versus v5's 34/96 in the pool containing a planner, and tied 40/96 in the other pool. The road scorer tied 34/96 and won 43/96, respectively. Each pool contains only 24 boards, and every recipient is simulated. [Lineups and seeds](boards.json)

The learned branch sent 1,190 offers in windows where v5 would have abstained on the same observation. Recipients accepted 629. After 557 of those acceptances, the planner's first paid action that turn was a kind the trade had just made legal. The narrower road branch sent 294 extra offers, recipients accepted 198, and 172 immediately led to a newly funded road as the first paid action. The broader learned branch changes both when the player negotiates and how it chooses an offer. [Confirmation cases and first changed observations](gameplay/confirmation/cases.jsonl.gz)

On the first confirmation board, seat one reached turn 10 holding three brick, one sheep and one wheat. V5 abstained. The road branch offered sheep to seat four for wood, got the exchange and built a road. The learned branch offered wheat to seat two for wood and received a refusal. All three reached the decision through the same action history. [Board 198954000, first case](gameplay/confirmation/cases.jsonl.gz)

## Human decisions and other models

| On seven held-out STAC games | Frozen v5 | Road | Learned |
| --- | ---: | ---: | ---: |
| Exact partner and price across 18 directed offers | 1 | 3 | 3 |
| Exact price, any partner | 2 | 4 | 5 |
| Exact partner and price among the 16 offers at the first proposal opportunity | 1 | 3 | 2 |
| Offers issued across 436 first proposal opportunities | 95 | 147 | 207 |

At one held-out decision, seat four held one wood, one sheep and two wheat. The player gave seat two one wheat for one brick and built road 18 on the next action. The road scorer matched that price and partner. The learned scorer requested the brick from the same player and offered sheep. V5 abstained. All three policies used the same recipient logic, which matched 45/56 actual replies, including zero of the two voluntary refusals. Always accepting matched 54/56. The sample provides little evidence for learning when a person will reject an offer. [Human offer choices, coverage and reply labels](HUMAN-OFFERS.md)

For a different question, condition on knowing a human made an offer and score the probability of the price and partner chosen. The learned model assigned more probability to the recorded offer than a prior using payment size alone. Mean log loss across the 17 representable held-out offers fell from 3.667 to 2.745 nats. The reduction was 0.922 nats, with a paired whole-game 95% interval of 0.655 to 1.282. One more recorded offer had an unsupported price shape and counts as a miss for exact agreement. [Conditional choice evaluation](choice-holdout.json)

A separate **spending model** learned which legal action kind a human would choose. On 585 discretionary decisions it matched 379 (64.8%), versus 336 (57.4%) for v5. The paired difference was +7.4 pp [−0.2, +13.7]. On the 300 decisions where the human paid for a build or card, the model matched 261 versus 228 for v5. It missed all 21 knight plays, where v5 matched 18. The model scores action kinds and has no target-location selector or full-game win result. [Spending model, examples and class breakdown](SPENDING.md)

The historical benchmark uses verified native menus on 12 four-seat STAC research league games. The repository also includes public trajectories for all 60 STAC games, the 105-board Champs Division 1 archive and the previously captured December competition evidence. The 12 games are a subset of the 60. One of the seven held-out replays ends at the last verified prefix. The two held-out samples in this report measure human choice agreement and simulator wins on different populations. [Data catalog](../../../datasets/README.md)
