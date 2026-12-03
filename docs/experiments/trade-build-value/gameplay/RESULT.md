# Matched gameplay with the tournament build forecast

The history forecast scorer won **806 of 2,100 confirmation assignments**. The learned trade scorer won 797 and the frozen v5 planner won 625. The incremental difference over learned trade ranking was **+0.43 percentage points**, with a paired whole-board 95% interval of **[-1.05, +1.90]**. The prespecified win and interval requirements for promotion were not met. [Frozen criteria](protocol.json) · [Confirmation estimates](confirmation/summary.json)

## Terminal wins

| Comparison | Boards × seats | Left / right wins | Change (pp) | Board 95% interval | Left-only / right-only wins |
| --- | --- | --- | --- | --- | --- |
| Terms and public history vs. Learned trade scorer | 525 × 4 | 806 / 797 | +0.43 | [-1.05, +1.90] | 128 / 119 |
| Terms and public history vs. Frozen v5 | 525 × 4 | 806 / 625 | +8.62 | [+6.33, +10.90] | 398 / 217 |
| Learned trade scorer vs. Frozen v5 | 525 × 4 | 797 / 625 | +8.19 | [+5.90, +10.48] | 396 / 224 |
| Terms and public history vs. Trade terms | 128 × 4 | 206 / 209 | -0.59 | [-2.15, +0.98] | 6 / 9 |
| Terms and public history vs. Fixed frequencies | 128 × 4 | 206 / 211 | -0.98 | [-2.93, +0.78] | 7 / 12 |
| Trade terms vs. Fixed frequencies | 128 × 4 | 209 / 211 | -0.39 | [-1.95, +1.17] | 8 / 10 |

The attribution panel comprised the same 128 prespecified boards for all five arms. Among those 512 assignments, v5 won 159, learned trade ranking 197, fixed frequencies 211, trade terms 209, and terms plus public history 206. The latter three use identical build values, feasible offers and safeguards. The historical signal determines the weight given to each possible next build. [Attribution protocol](prior-panel.json) · [Each arm on the same boards](confirmation/summary.json)

The earlier pilot completed all 128 assignments across four arms. Wins were 46 for v5, 56 for learned ranking, 58 for the history forecast, and 54 for terms. Pilot and confirmation account for 7,836 arm-game outcomes, plus 20 excluded smoke outcomes. Identical active arms share deterministic play up to their first different offer. [Pilot](pilot/summary.json) · [Smoke and independent full-game check](smoke/standalone-check.json)

Against three v5 rivals the history scorer won 340/1052, compared with 341 for learned ranking (-0.10 pp, [-2.00, +1.81]). Against v5 plus the ore–wheat–sheep and port specialists, it won 466/1048 versus 456 (+0.95 pp, [-1.24, +3.24]). The specialist players respond to offers through a seeded heuristic.

The learned package also beat the frozen v5 proposer within each lineup. Against three v5 rivals it won 341/1,052 versus 275/1,052 (+6.27 pp, 95% interval [+3.14, +9.32]). Against the mixed lineup it won 456/1,048 versus 350/1,048 (+10.11 pp, [+6.68, +13.45]). This package preserves v5’s ordinary play and protected proposals, then adds participation and learned price selection at previously skipped opportunities. The comparison measures their combined effect. [Opponent-specific estimates](confirmation/summary.json)

## Trades and subsequent purchases

| Arm | Assignments | Windows | Extra offers | Accepted extra | First paid action used newly legal kind | Proposal median / p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| Frozen v5 | 2100 | 35637 | 0 | 0 | 0 | 0.29 / 8.61 |
| Learned trade scorer | 2100 | 35636 | 11784 | 6044 | 5318 | 0.79 / 12.30 |
| Terms and public history | 2100 | 35654 | 11876 | 6206 | 5395 | 1.14 / 16.22 |
| Trade terms | 512 | 8789 | 2888 | 1498 | 1291 | 1.08 / 12.86 |
| Fixed frequencies | 512 | 8795 | 2916 | 1504 | 1296 | 1.08 / 12.99 |

The first offer changed on 1254 of 2100 paired assignments. 721 changed the resources alone and 533 changed both the resources and recipient. On those matched positions the history offer was accepted 711 times and the learned offer 615 times. The history scorer received a complete verified focal history on 35,654 of 35,654 proposal windows. [Case records](confirmation/cases.jsonl.gz)

Among accepted extra offers on the history scorer’s path, the next same-turn outcomes were 2,503 roads, 61 settlements, 32 cities, 3,268 development purchases and 342 turn endings before any such action. This label includes free roads. There were 0 terminal deals with no subsequent observable action or explicit turn ending.

| Forecast on the same accepted history-arm deals | Deals | Top-one agreement | Log loss (nats) | Multiclass Brier |
| --- | --- | --- | --- | --- |
| Terms and public history | 6206 | 35.8% | 1.372 | 0.728 |
| Trade terms | 6206 | 76.4% | 1.250 | 0.641 |
| Fixed frequencies | 6206 | 40.3% | 1.464 | 0.744 |

History minus terms log loss on the same deals was +0.122 nats with whole-board 95% interval [+0.108, +0.136]. The simulated offers were selected specifically to newly fund roads or development purchases and the subsequent actor followed v5. The human tournament training data contained all eligible completed domestic exchanges. The full-game win endpoint includes declined offers and games with no changed offer. [Per-arm forecast reliability and paired differences](confirmation/summary.json)

## A matched decision

The first confirmation disagreement with a full actor snapshot from the prespecified sample was on board 198966000, seat 1, turn 62. The player held 2 sheep, 2 wheat. Both rankers started from the same public history and 6 admissible offers. Seat numbers here start at one.

**Terms and public history.** Offered sheep to seat 3 for ore. The recipient accepted. The subsequent first build or purchase was a development card.

**Learned trade scorer.** Offered wheat to seat 3 for ore. The recipient accepted. The subsequent first build or purchase was a development card.

The cases include both offers, their common pre-action trace and the rank components observed before the branch. The particular offer comparison alone cannot identify the cause of the eventual win. [All decisions and wins](confirmation/cases.jsonl.gz) · [Replay and statistical methods](REPRODUCE.md)

Independent verification checked all 2,100 assignments and 7,324 arm outcomes, checked fixed forecasts for 29,464 fallback offer records and audited 1,561 first-difference records across the comparisons. The verifier reproduced the fixed confirmation replays, per-arm results and whole-board intervals, including the 128-board attribution subset. [Verification receipt](../verification/confirmation-verification.json)
