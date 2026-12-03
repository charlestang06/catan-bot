# What the learned price and partner ranking adds

The learned trade scorer won **68 of 128** fresh matched assignments (53.1%). A price-size prior using the exact same offer policy won **48 of 128** (37.5%). The paired gain was **15.6 percentage points**, with a 95% whole-board bootstrap interval of **+7.8 to +23.4 points**. The learned scorer won 26 games that the prior lost. The prior won six that the learned scorer lost. Both won 42 and both lost 54. [Board and seat assignments](boards.json) · [Panel outcomes](panel/summary.json)

## Which decisions changed

Both scorers paid exactly one card in all 1,544 fallback offers. The learned scorer chose different resources or partners in 122 of the 128 games. At the first difference, 54 pairs changed only the resources traded, 36 changed only the recipient, and 32 changed both. All 122 comparisons started at an identical actor-visible state with both scoring rules willing to send an offer. The other six pairs had identical complete action and offer histories. [Paired cases](panel/cases.jsonl.gz)

The recipients accepted the learned offer in **61/122** of those first differing states (50.0%) and the prior's offer in **85/122** (69.7%). Both were accepted in 49 pairs, only the learned offer in 12, only the prior offer in 36, and neither in 25. The focal player's next paid action that turn used a newly enabled action kind in 52 learned cases and 64 prior cases. More accepted trades and more immediately funded spending would both have selected the lower-win scorer here. These paired decisions establish the effect of changing the full ranking rule. The individual feature contributions and the separate effects of price and partner selection remain open. [First-offer checks and example](panel/first-offers.json)

On the first changed board in seed order, **198958000**, seat 1 reached turn 10 with one brick, three sheep and two wheat. Both rules asked seat 4 for ore to buy a development card. The prior offered the sole brick. The learned scorer offered wheat, which the focal settlements produced more readily than brick. Its recipient features also favored that offer. Seven safe directed offers qualified, including three one-card prices. Seat 4 declined both offers. Seat 1 eventually won under the learned rule and lost under the prior. The first offer did not procure the ore in either run. [Recorded actor view and scores](panel/first-offers.json)

## Frequency, timing and opponents

The denominators below count first normal post-roll proposal windows on each arm's own trajectory. After a change, different game lengths and hands can create different numbers of opportunities.

| Panel measure | Learned ranking | Size prior |
|---|---:|---:|
| All focal offers per window | 1,126/2,323 (48.5%) | 1,131/2,265 (49.9%) |
| Fallback offers per window | 768/2,323 (33.1%) | 776/2,265 (34.3%) |
| Accepted fallback offers | 413/768 (53.8%) | 443/776 (57.1%) |
| Newly funded kind used on next spend | 355/768 (46.2%) | 381/776 (49.1%) |
| Median / p95 proposal latency | 0.92 / 20.84 ms | 0.90 / 20.53 ms |
| Wins with a protected planner rival | 25/64 | 17/64 |
| Wins with a heuristic rival | 43/64 | 31/64 |
| Wins by starting seat 1 through 4 (32 each) | 20, 17, 15, 16 | 15, 9, 13, 11 |

Both implementations enumerated the full safe menu for timing. Each latency covers the focal proposal call, including unchanged parent guards. Observation capture, the opponent reply and offline auditing are outside the timer. Opponents followed the simulated mixed pool's existing response policies. The simple comparator uses fixed enumeration order for ties, so this result establishes an advantage against that particular price and partner rule. Human opponents and other partner heuristics may respond differently. No deployment decision uses this diagnostic. [Per-arm metrics](panel/summary.json) · [Sealed protocol](protocol.json)

## Design and verification

Before play, the experiment froze 32 unique layouts on seeds 198958000 through 198958031 and an excluded smoke layout on 198958900, disjoint from the previous gameplay panels. Every board rotated all four focal seats. Each pair shared setup, ordinary play policy, clockwise rival identities, deck, turn-keyed dice and theft randomness. The unchanged v5 proposal and win guards ran before any funded-road or development-card fallback could be sent. On each eligible fallback menu, the learned arm used the eight frozen conditional-logit weights. The comparator used the original smoothed development size counts of 17 for one card and two for two cards. Each size's mass was divided equally among its eligible safe price/partner options. Both used the original enumeration order for ties. [Ranking implementation](ranking.py) · [Original fitted weights](../learned-choice.json)

The excluded smoke completed eight games, with one learned and three prior wins. The evaluation ran 256 complete games in 177.9 seconds with four workers. The interval uses 20,000 draws over 32 whole boards, preserving each board's four paired seat outcomes. The harness checked all 16 setup actions per pair, 8,481 common-turn dice rolls, and 638 focal-window histories up to and including the first divergence, or through termination for identical paths. An independent replay of every learned fallback decision on 1,956 views matched the original frozen implementation. All 1,902 prior-arm views agreed with the original on whether a fallback was available. The verifier recomputed both prices on every saved first-divergence observation and reproduced the complete first changed smoke and panel game pair from their seeds, including terminal traces. [Reproduction commands](REPRODUCE.md) · [Verification code](verify.py)
