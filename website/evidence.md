# Evidence behind the research guides

Use these notes to check the exact numbers behind the [experiments](experiments.md), [reinforcement learning guide](reinforcement-learning.md), and [external benchmark](sota.md). The [evaluation guide](method.md) explains the difference between win counts, paired differences, and uncertainty.

## Early self-play

### Intermediate rewards

Two training runs continued from the same 256-game checkpoint for another 2,048 games. One rewarded only the eventual winner. The other also rewarded progress in points, production, and build readiness. Each opponent lineup used 32 fresh boards and four seat rotations. The historical evaluator allowed one outgoing offer per turn. All 896 evaluation games resolved.

| Three opponents | Progress rewards | Winner only | Parent checkpoint | Rule-based V8 control |
| --- | ---: | ---: | ---: | ---: |
| Parent checkpoints | 89/128 | 94/128 | 40/128 | — |
| Rule-based V8 planners | 0/128 | 0/128 | 0/128 | 31/128 |

Against the parent checkpoints, the paired win-rate difference for progress rewards versus winner-only was −3.9 percentage points (95% whole-board interval −14.1 to +6.3). Against the planners, the progress agent took 72 of 84 available settlement or city choices. It never had either option after setup in 73 games. It was involved in 1,035 trades, compared with 131 for the V8 control. Its openings produced less and covered fewer resource types than the planner's. The comparison used one training seed and did not isolate the contribution of the opening.

The local reward-shaping report and match summaries are in the research checkout under `docs/experiments/e2e-progress/`. See `README.md`, `final-parent.json`, and `final-v8.json`.

### More self-play under multi-offer rules

A separate native study tested four checkpoints from one run using proximal policy optimization (PPO), a reinforcement learning algorithm. Each checkpoint faced three V9 planners across 32 boards in all four seats. All games resolved under the native multi-offer rules.

| Focal policy | Wins | Model call median / p95 |
| --- | ---: | ---: |
| 192-game checkpoint | 17/128 | 2.57 / 11.92 ms |
| 512-game checkpoint | 22/128 | 2.48 / 8.91 ms |
| 1,024-game checkpoint | 17/128 | 2.46 / 5.63 ms |
| 2,048-game checkpoint | 20/128 | 4.96 / 91.21 ms |
| V9 control | 26/128 | — |

The 2,048-game checkpoint trailed the V9 control by 4.7 percentage points (paired 95% whole-board interval −10.9 to +1.6) and gained 2.3 points over the 192-game checkpoint (−4.7 to +8.6). Every endpoint missed the development win-count gate. Neural timing covers complete voluntary calls on the shared host.

The local learning curve and match summary are in the research checkout under `docs/experiments/e2e-v9/native-ppo-2048/`. See `RESULTS.md` and `production/summary.json`.

## Learning from alternative moves

One policy learned from paired simulations of individual spending choices. It won 9/64 against three V9 opponents in fresh multi-offer games. The starting checkpoint won 10/64. The paired difference was −1.56 percentage points (95% whole-board interval −10.94 to +7.81). All games resolved. The guided policy's calls took 2.41 ms at the median and 5.51 ms at p95.

The local spending-move report and match summary are in the research checkout under `docs/experiments/e2e-v9/ordinary-multifuture/`. See `results.md` and `production/summary.json`.

In a separate full-turn pilot, both learners started from the same checkpoint and used the same simulator budget. The guided learner won 26/64 to 16/64 against three released V10 opponents, a paired gain of 15.63 percentage points (95% whole-board interval +3.13 to +29.69). Both won 11/64 against three experimental V11 opponents (0.00 points, interval −14.06 to +12.50). The teacher's completed branches came from one qualifying training board. The two training runs also faced different opponent populations. {repo}`Detailed results and archived uncertainty <docs/neural-policy-results.md#what-changed-wins>`

## External benchmark

The [common-table results](sota.md#common-table-results) cover all 24 seating orders twice on 12 boards. Compact256 recorded no worker fallbacks.

V12 led V11 by 18.8 percentage points. The 95% interval adjusted for multiple comparisons was −4.2 to +41.7. Both adjusted gaps over the other two players favored V12. {repo}`Common-table protocol and pins <docs/experiments/catan-and-ai/README.md#common-table-confirmation>` · {repo}`Verified common-table outcomes <docs/experiments/catan-and-ai/common-table-results.json>`

The fixed-opponent panels used eight fresh boards for each lineup. Each bot played all four seats. All 64 games per panel resolved and the intervals resampled whole boards.

| Three opponents | V12 | V11 | Paired gain in percentage points (95% interval) |
| --- | ---: | ---: | ---: |
| catanrl-v2 | 11/32 | 3/32 | +25.0 (+9.4 to +40.6) |
| TSVRN9 v89w | 20/32 | 17/32 | +9.4 (−18.8 to +37.5) |

V12 recorded one fallback in the TSVRN9 panel and zero in the catanrl-v2 panel. Decision timings and host load are documented with the outcomes. {repo}`catanrl-v2 confirmation <docs/experiments/catan-and-ai/compact256-catanrl-v2-confirmation-results.json>` · {repo}`TSVRN9 confirmation <docs/experiments/catan-and-ai/compact256-v89w-confirmation-results.json>`
