# Can v8 choose a better route to ten after an Army race?

**Keep stock v8 as the tournament default.** The new rule won **39 of 128** fresh games, exactly the same boards as stock. The waiting-cost and four-turn Army rules each won **38**. The challenger reached 49 eligible purchase menus, ran full continuations on eight, and settled on all 49. It gained one win over each earlier pricer by retaining stock's settlement on a mixed-field board. [Native outcomes and paired comparisons](arena/README.md)

| Independent games from setup | Stock v8 | Waiting-cost rule | Four-turn Army rule | New continuation rule |
| --- | ---: | ---: | ---: | ---: |
| Three v8 opponents, 64 boards | 15 | 15 | 15 | 15 |
| V8 and two specialists, 64 boards | 24 | 23 | 23 | 24 |
| **All 128 boards** | **39** | **38** | **38** | **39** |

The one win over the older pricers came on board **998731123**. On turn 51 stock and the challenger settled vertex 12. The agent took Army on turn 75, then upgraded that same vertex to win on turn 79. Both older rules instead drew Road Building. On turn 71 the agent built a settlement at neighboring vertex 13, permanently blocking its own target. It finished on six points while seat 3 won. The paired advantage over either earlier rule was **+0.78 percentage points** (95% interval **0 to +2.34**). The challenger gained zero over stock. [Arena case and final scores](arena/README.md)

## Where the forecast chose the wrong purchase

The independent 128-board position screen found 64 eligible menus. We played both purchases on 216 matched futures from 24 positions. Five of the 64 menus activated the new forecast. Across those five, buying won **17/60** against **10/60** for settling. The new rule picked the branch with fewer observed wins in all four positions with unequal counts, and the fifth tied. Each position supplied 12 matched futures. The only new buy over stock, vertex 37, was assigned a 27.8-point advantage but won **5/12**, versus **6/12** for settling. The estimated change from this first decision was **−0.07 percentage points** per scheduled board versus stock, with a fixed-position chance interval of **−0.39 to +0.26**. [All positions, sampling weights and uncertainty](positions/README.md)

At vertex 0, three players each had two played Knights. The new estimate put the focal seat's chance to win after buying at zero. It won **8/12** after buying and **4/12** after settling. Eleven of 12 first cards were Knights. The real remaining deck held seven Knights in 12 cards. Even conditional on a Knight, the model forecast 0% focal wins for buying and 33% for settling, while the observed comparison was 8/11 versus 3/11. Across the 37 Knight-first futures in all five fresh positions, the new four-turn estimates improved the Brier score for holding Army (0.190 to 0.108), while worsening exact-site recovery (0.199 to 0.309) and city construction (0.265 to 0.363). This is the held-out counterpart to the six earlier cases below. [Fresh forecast calibration](positions/README.md)

At the one fresh purchase position where seat 2 tied the incumbent on played Knights, buying won **3/12** with ordinary v8 follow-through, versus **0/12** for settling. All four immediate Knight draws took Army on the following own turn and recovered the named settlement, yet all four lost. All three blind-buy wins started with a hidden victory-point card. A commitment to the existing city after buying reduced wins from **3 to 0**. The frozen challenger chose to settle at this position. [All six routes at vertex 14](post-award/README.md)

From eight fresh post-award funding decisions, stock won **40/96** matched futures, always pursuing the named city won **42/96**, and always pursuing the named site also won **42/96**. The public chooser kept stock in all eight positions. Seven were initial awards. In the sole fresh takeover, stock had already built a city before the competing plans became available, and all plans won **10/12**. [Post-award results and cases](post-award/README.md)

Across **17 actual championship transfers in 14 games**, the new Army holder won eight times, the displaced holder once, and a player outside the transfer eight times. Two recipients built cities on their takeover turn in contrasting games. One moved ahead of every rival and went on to win. The other still trailed a player on eight visible points who won two table turns later. [Two championship timelines](tournament/README.md)

## What changed in the experimental agent

At the first eligible card-versus-settlement decision, the challenger checks whether an extra Knight could matter to the Army race. If so, it samples possible rival hands and development cards from the focal player's information. Each sampled world becomes a pair of complete games. One starts by buying a blind card, the other by building the exact settlement. All four players then make ordinary v8 purchases, trades and award decisions until one of them wins. Eight pairs cover every possible first card face and give two estimates of each seat's chance to reach ten. A focal difference of at least 12.5 percentage points can override the previous Army purchase rule. [Implementation](candidate.py) · [Decision rule and information assumptions](METHOD.md)

A separate policy acts after the focal seat actually gets Army. It can keep ordinary v8 spending, fund an existing settlement's city upgrade, or aim roads and trades at a specific settlement vertex. It compares these plans in six public-sampled worlds and then executes one of the three on independent native futures. We tested a direct link between the first purchase and its next named build on the fresh vertex-14 position. [Spending implementation and cases](post-award/README.md) · [Six routes at vertex 14](post-award/CROSSED.md)

## Did real purchases fix the earlier forecasts?

On the same 22 recorded Knight draws where the old model overpredicted building, the new estimate for a city within four own turns fell from **59% to 32%**, against **27% observed**. Exact-site recovery moved from **92% to 45%**, against **59% observed**, but errors grew when scored at the individual positions. At vertices 36, 11 and 26 the new model gave recovery zero probability. The agent reached those sites on **six of ten** Knight futures. The new model also gave a rival zero probability of finishing within four turns in this sample. A rival actually finished on **four of 22**. [Matched forecasts and Brier scores](archive/README.md)

The reconstruction starts v8 without the focal agent's existing destination and funding memory. Each Knight forecast also rests on only a few simulated Knight draws. Either could produce an extreme site estimate. On the known vertex-39 decision, generating one eight-pair quote took **9.9 CPU seconds**. The current implementation is an offline experiment. [Measured cost and historical comparison](archive/README.md)

## Next change to test

Test how much of the error comes from discarding the focal agent's destination and funding commitments. The agent already knows which vertex it has been pursuing and which resources it has reserved. A separate four-turn experimental planner in the working tree carries that memory forward and samples 32 Knight worlds. The 512-game result here applies to the eight-world terminal-win planner. Compare memory carried versus reset at the **same** sampling budget and horizon, starting with the three false-zero site forecasts. Then hold memory fixed and vary the sample budget. Confirm any improvement on fresh contested positions using exact-site recovery, four-seat winner probabilities and purchase wins. [Historical errors by position](archive/README.md) · [Recorded purchase sequences](positions/README.md) · [Separate four-turn Army experiment](../largest-army-race/README.md)

## How to read the evidence

| Test | Decision it evaluates |
| --- | --- |
| 128 distinct boards played from setup under four policies | Whether the purchase change increases wins in normal play, including boards where it never activates. [Full games](arena/README.md) |
| 128 different boards screened for the first eligible purchase | Which seats actually win from the same hidden state after a card or the exact settlement, and how often the city, site or award forecasts come true. [Paired positions](positions/README.md) |
| 96 other boards screened for an actual focal Army acquisition | Whether funding a named city or a named site changes the winner after the award. [Post-award continuations](post-award/README.md) |
| Previously measured purchase positions and the known takeover at vertex 39 | Whether the forecast corrects earlier city and site errors on identical recorded decisions. These historical cases are separate from the 352 new boards. [Archived purchase forecasts](archive/README.md) · [Vertex 39](post-award/README.md) |
| 105 Division 1 championship games | What humans bought after taking Army and which player ultimately won. [Championship cases](tournament/README.md) |

The 352 fresh layouts are distinct across the three panels. Both opponent fields and all four focal seats are represented equally within each schedule. The mixed field seats a stock v8 opponent and two specialists. The candidate models opponents as stock v8, including in this field. Public reconstruction also starts with fresh planner memory and only the available event history. The controlled evaluation retains the table's real hidden hands and carried-over planner memory. [Protocol](PROTOCOL.md) · [Public-world limitations](METHOD.md)

From the repository root, run `.venv/bin/python docs/experiments/army-purchase-continuations/verify.py` for an independent recount of the native winners, position assignments and tournament transfer roles. The linked panel reports provide commands to regenerate games and check their traces against the journals.
