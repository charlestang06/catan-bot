# Four-player Catan AI benchmark

V12 Compact256 had the most wins in the 48-game common-table
benchmark. Its lead over V11 remains uncertain after the preregistered
multiple-comparison adjustment. The ranking applies to the four pinned
policies below under the frozen multi-offer rules.

## Common-table results

| Policy | Wins | Win rate |
| --- | ---: | ---: |
| V12 Compact256 | 24/48 | 50.0% |
| V11 Posterior Counters | 15/48 | 31.3% |
| catanrl-v2 four-player greedy | 5/48 | 10.4% |
| TSVRN9 v89w | 4/48 | 8.3% |

All games resolved and V12 recorded zero worker fallbacks. V12 led
V11 by 18.8 percentage points, with a familywise 95% interval of
−4.2 to +41.7 points. Its gaps against catanrl-v2 and v89w were
+39.6 and +41.7 points, with adjusted intervals of +22.9 to +56.3
and +29.2 to +54.2 points, respectively. The sole-leader criterion
requires all three intervals to exclude zero in V12's favor.
[Verified common-table receipts](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/common-table-results.json)

## Local development results

| Opponent lineup | Board | V12 wins | V11 wins | Unresolved games |
| --- | ---: | ---: | ---: | ---: |
| Three TSVRN9 v89w copies | 986120604 | 2/4 | 4/4 | 0 |
| Three catanrl-v2 four-player greedy copies | 986120606 | 1/4 | 2/4 | 0 |
| Catanatron Simple, Random, and Weighted Random | 986120602 | 4/4 | 4/4 | 0 |

Each arm played all four focal seats with matched board and chance seeds.
Three additional one-board Catanatron calibration fields used three
copies of a single menu policy. Both V12 and V11 won 4/4 in each field.
One V12 game against Simple used a worker fallback. [Manifests, game receipts,
and reproduction commands](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/README.md)

| Opponent | Upstream pin | Domestic trading |
| --- | --- | --- |
| TSVRN9 v89w | `d8f15330c14ecf7e63a310407adc2b6e7b18c265` | Proposes, accepts or declines, and chooses a partner |
| catanrl-v2 four-player greedy | `openhex-4p-v2.4`, PPO epoch 3650 | Declines offers |
| Catanatron menu players | `ecf931181b9a65bb4116a2153fb78c16f1438e00` | Declines offers |

The frozen development and confirmation tables use the multi-offer market
with clockwise replies. The current V12 release table also publishes
counteroffer terms, resource bank counts, and typed discards. A separate
release development panel used those rules against one v89w, one
catanrl-v2, and one Catanatron Weighted Random seat. Released V12 won
4/4 on board 986120608 and the heuristic control won 0/4. All eight
games resolved. V12 recorded zero worker fallbacks, rebuilds, losses,
or resyncs. Its per-game decision p95 ranged from 248 to 541 ms under
concurrent load. [Release panel manifest](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/release-v12-mixed-development.json) · [Verified game receipts](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/release-v12-mixed-development-results.json)


For catanrl-v2, the bridge reconstructs an exact seat snapshot when
atomic discards interrupt event replay. The worker validates the chosen
move against the referee's legal menu.

## catanrl-v2 confirmation

Against three pinned catanrl-v2 copies on eight fresh layouts, V12
won **11/32 (34.4%)** and V11 won **3/32 (9.4%)**. V12 gained eight
paired wins and lost none, a difference of **+25.0 percentage points**
with a 95% whole-board interval of **+9.4 to +40.6 points**. All
64 games resolved. V12 recorded zero worker fallbacks, rebuilds,
losses, or resyncs. Per-game focal decision p95 was 209–613 ms for
V12 and 6–29 ms for V11 under concurrent load. [Verified confirmation receipts](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/compact256-catanrl-v2-confirmation-results.json)

## TSVRN9 v89w confirmation

Against three pinned v89w copies on eight fresh layouts, V12 won
**20/32 (62.5%)** and V11 won **17/32 (53.1%)**. V12 gained eight
paired wins and lost five. The difference was **+9.4 percentage
points**, with a 95% whole-board interval of **−18.8 to +37.5 points**.
All 64 games resolved. V12 recorded one fallback and zero worker
rebuilds, losses, or resyncs. Per-game focal decision p95 was
140–662 ms for V12 and 7–33 ms for V11 under concurrent load.
[Verified confirmation receipts](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/compact256-v89w-confirmation-results.json)

## Strength evidence

The confirmation panels use eight new boards per opponent and four seats
per board, with 64 games per panel. The readout pairs by board and seat
and resamples whole boards for the 95% interval. In this design, the
opponent lineup stays fixed across both arms, so the paired effect
measures V12 versus V11 in that field.

A separate common-table panel seats one copy each of V12, V11, v89w, and
catanrl-v2. It schedules 48 games on 12 boards, with every labeled seat
order represented twice. The ranking uses wins from those games and
resamples whole boards within lineup order to quantify win-rate gaps.
It requires every game to resolve and applies a familywise correction
before naming a sole leader. [Common-table protocol](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/catan-and-ai/README.md#common-table-confirmation)

An earlier Compact256 qualification measured the native control against
three 64-visit FP32 Lanzenbrecher opponents on eight boards. Native
Compact256 won 7/32 and its batch-trading variant won 8/32. That panel
used the registered mixed-worker bridge. [Compact256 qualification](https://github.com/charlestang06/colonist-rl/blob/main/docs/experiments/v12-compact256/README.md)

The selected opponents come from the public Catan AI catalog and have
published pins and a practical local integration path. [Catan & AI](https://catan-and-ai.org/github-1/)
