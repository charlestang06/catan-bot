# Experiment results at a glance

Use this index to find a study. Each row uses its own opponents and boards. For dated policy choices, see the [decision log](DECISION-LOG.md).

| Area | Finding | Evidence |
| --- | --- | --- |
| V9 discards | On eight development boards, whole-hand valuation and finalist search each won 21 of 32 matched assignments, compared with 17 for the former default. The mean time per discard action was 0.14 ms for valuation and 1.40 ms with search. | [Discard policies and matched results](v9-discards/README.md) |
| V9 planner speed and variants | The directed player used 13.2% less decision CPU on 28 matched boards with identical game traces. On separate 336-board tests, robber won 181 games to the directed control's 173 and neural spending won 166 to 171. With directed trading, combining them tied robber alone at 31 wins on 56 fresh seat assignments. The default V9 pairs the combined planner with dynamic trading. | [Planner release results](v9-planner-release/README.md) |
| Negotiated V9 opening prices | On 512 matched boards with frozen classic V9, asking for the same card at a lower opening price when worthwhile reduced 2-for-1 openers from 24.6% to 10.6% and cards paid per card acquired from 1.25 to 1.19. Wins rose from 186 to 198 (+2.34 percentage points, paired 95% interval −0.59 to +5.27). Negotiated pricing is selectable. | [Price comparison](negotiated-pricing/README.md) |
| Dynamic V9 trading | On 512 matched boards, the dynamic trader won 186 times versus 160 for released V9 (+5.08 percentage points, paired 95% interval +0.39 to +9.77). It closed multiple deals on 744 turns. Another 768 games isolated three trading features. | [Trading results](dynamic-market-arena/README.md) |
| Funding scoring builds | Funding improved mean capped VP by 0.115 over v5 across 768 paired assignments; the win-rate interval included zero. The maintainer promoted it to the default. | [Funding](funding-default/README.md) |
| Destination planning | V7 reached its first-road target in 54/128 games versus 22/128 for v6. Both won 50/128; the maintainer made destination planning the default. | [Destination promotion](destination-policy-promotion-2026-12-03/RESULT.md) |
| Learned trade pricing | Learned pricing won 559/1,536 versus 449/1,536 for protected v7 in the primary confirmation. It became the default; a later v8 panel won 88/256 versus 82/256, with an interval spanning zero. | [V7 confirmation](v7-trade-promotion/RESULT.md) · [V8 panel](v8-pricing-at-scale/README.md) |
| Rival purchase planning | The opt-in planner and stock v8 each won 26/96 independent games. The forecast improved purchase prediction, but changed decisions did not add a focal win. | [Rival purchases](v8-rival-purchase/README.md) |
| Waiting to settle | The opt-in waiting-cost pricer and stock v8 each won 126/384 fresh games; the same player won each pair. | [Extended evaluation](waiting-cost-pricer/extended/README.md) |
| Opening models | The fixed epoch-180 settlement model won 40/128 against three v8 rivals versus 34/128 for stock; the paired interval included zero and the model remains experimental. | [Settlement snapshot](hexn-reproduction/opening-ssl-180/README.md) |
| Self-supervised forecasting | The expanded model reduced fresh-board point-gain log loss by 16.1% versus the pilot. Its robber policy won 248/768 versus 243/768 for stock, with a win-rate interval spanning zero. | [Forecast and games](v8-ssl-scale/README.md) |
| Tactical and strategic variants | Many road, card, robber and route changes failed to establish a win improvement; the released v8 choices were retained. | [Tactical decisions](v8-tactical-decisions/README.md) · [Routes to ten](v8-routes-to-ten/README.md) · [Strategic continuations](v8-strategic-continuations/README.md) |

Starting a study? Freeze the baseline and success criteria before running matched games. [Experiment quickstart](../experiment-quickstart.md)
