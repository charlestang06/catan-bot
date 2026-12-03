# Passing on selected fallback trades with v5

**Keep sending the learned scorer’s offers on the archived v5 planner.** On 192 fresh confirmation boards, the learned policy won 272 of 768 assignments. Suppressing the offers flagged by the new model yielded 266 wins, a paired change of **−0.78 percentage points** with a 95% whole-board interval of **−1.95 to +0.39**. The learned scorer itself beat protected v5 by **+6.90 points** [+3.26, +10.55]. The 24-board pilot also favored sending, 37/96 versus 36/96, and protected v5 won 25/96. The gate missed both parts of the v5 promotion rule. [Frozen criteria](../protocol.json) · [Pilot](pilot/summary.json) · [Confirmation](confirmation/summary.json)

| Confirmation comparison | Wins on 768 identical assignments | Difference (pp) | 95% interval (pp) | First-only / second-only wins |
| --- | ---: | ---: | ---: | ---: |
| Gate vs. learned | 266 / 272 | −0.78 | −1.95 to +0.39 | 8 / 14 |
| Learned vs. protected v5 | 272 / 219 | +6.90 | +3.26 to +10.55 | 132 / 79 |
| Gate vs. protected v5 | 266 / 219 | +6.12 | +2.60 to +9.77 | 128 / 81 |

Against three v5 rivals, the gate won 119/384 games, learned won 124 and v5 won 93. Against one v5 rival and two specialists the counts were 147, 148 and 126. Learned gained 8.07 percentage points [+3.39, +13.02] in the first pool and 5.73 [+0.26, +10.94] in the second. All four focal seats played every physical board. The smoke, pilot and confirmation had 12, 288 and 2,304 complete policy outcomes respectively. [Seat and pool contrasts](confirmation/summary.json)

## Which offers changed

The gate withheld 185 of the 4,343 otherwise eligible fallback offers it encountered (4.26%). Its first withheld offer changed 154 of 768 paired games. The remaining 614 matched in every action through the terminal winner. At 90 of the 154 first changed offers, the recipient accepted when learned sent. In those 90 assignments the proposer won 26 games when sending and 20 with the gate. The intended recipient won 42 and 46 respectively. Across all 154 first disagreements the proposer won 50 and 44 and the intended recipient won 71 and 75. These descriptive counts include later differences between the two trade policies. The separate held-out continuation study isolates the first offer with identical subsequent play. [Per-game cases](confirmation/cases.jsonl.gz) · [Single-offer holdout](../holdout/README.md)

| Policy | Actual proposal windows | Fallbacks sent | Fallbacks accepted | Proposal median / p95 (ms) |
| --- | ---: | ---: | ---: | ---: |
| Protected v5 | 13,181 | 0 | 0 | 0.34 / 14.44 |
| Learned | 13,128 | 4,356 | 2,208 | 0.97 / 19.63 |
| Gate | 13,144 | 4,158 | 2,098 | 0.87 / 16.26 |

These whole-call times cover different policy trajectories and machine loads. To measure the added decision cost on common inputs, a post-run timing pass evaluated the gate on the same 152 stored development offers three times each after warmup. The incremental veto had median cost **0.36 ms** and p95 **1.95 ms** per eligible fallback. [Veto timing](confirmation/latency.json)

## One accepted offer the gate withheld

On board 199105002, seat two was on five public points, with three wood, two sheep and one wheat. On turn 63 the learned scorer offered one wood to the seven-point leader, seat four, for a brick. Seat four accepted and seat two built road 21. The gate estimated that sending reduced the proposer’s win chance by 4.44 points and increased the recipient’s by 0.07 points. With the gate the proposer passed and ended the turn. Both branches used the identical ordinary planner. [Common pre-action state, offer and estimates](confirmation/decision.json)

On seat four’s following turn, the recipient built road 69 and bought a development card in both games. It also built road 66 in the game with the accepted offer. The proposer ultimately won the game in which it made the exchange. Seat four won when the proposer passed. The extra road for the rival was real, but the trade also funded the proposer’s immediate road. This example was selected as the first accepted withholding in frozen board/seat order. Both end-to-end traces reproduced in separate replays. [Paired actions and terminal winners](confirmation/decision.json)

## Verification

The independent verifier reconstructed the 768 assignment identities, all three full win tables, all paired intervals, each first withholding and every unchanged trajectory. It recomputed the gate on the saved full actor view and replayed the three arms separately at one prespecified seat from each lineup. The revised tie-coupling rule applies to all three v5 arms. The earlier known rejection-metadata counterexample now matches on 241 subsequent choices. Two development continuations retained different winners because the frozen recipient’s ordinary early-city-saving policy counted a trade reply as a rolled turn. The primary comparisons include the frozen policy’s actual response behavior. [Verification receipt](confirmation/verification.json) · [Reproduction](REPRODUCE.md) · [Model sensitivity](../model/README.md#rejected-offers-and-residual-policy-state)
