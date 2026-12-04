# Keeping a choice of purchases after discarding

On 64 new boards, stock and the adaptive policy won the same **21 games**. Only two boards offered a qualifying scoring discard, and both were in the mixed lineup. One retained hand changed. On board 811280015, stock kept two wood, one brick, one sheep and one wheat. The planner kept one wood, two brick, one sheep and one wheat. Both could still pay for settlement 43. The game went to a different rival in the two branches, and the focal seat lost both. On board 811280011 both retained exactly two wheat and three ore. The 96-board reserve did not open. [Full board outcomes](screen-boards.jsonl.gz) · [Strata and win reversals](screen.json)

The earlier experiment prioritized an exact scoring build and could force v8 to buy it. Here the player compares every legal retained hand against 32 common possible income paths. When another seat rolled the seven, the model gives the focal player a 50% chance of losing one card, without checking robber victim eligibility. Each path offers a choice of a city, settlement, award road, expansion road plus named-site cost, or development purchase where available. The model credits nominal production, which can exceed bank supply. Known lower bounds on bank stocks constrain exchanges. The score credits the best recipe, adds one fifth of the second-best recipe's value, and gives more weight to the next spending opportunity than to the one after it. After discarding, ordinary v8 chooses every move and offer. A future seven produces no income in the projection. Further robber moves, future discards, contested construction and unknown draws are resolved in the full game. [Candidate and evaluation](experiment.py) · [Protocol](PROTOCOL.md)

## Replaying hands that could score

Sixteen archived games presented a qualifying discard. All three policies replayed each original game from setup. We also sampled four different continuations from the exact hand and board at each discard. Within a continuation all policies received the same future dice, steals and reshuffled remaining deck. The 64 new continuations therefore represent **16 underlying positions**. [All retained hands, purchases and final scores](fork-boards.jsonl.gz)

| Player | Wins on 16 original games | Named purchase completed | Wins on 64 alternative futures | Named purchase completed |
| --- | ---: | ---: | ---: | ---: |
| Stock v8 | 11 | 12 | 38 | 50 |
| Earlier forced purchase | 10 | 15 | 41 | 58 |
| Adaptive hand, free choice after discarding | 9 | 14 | 42 | 53 |

The adaptive hand lost two stock wins on the original games. On alternate futures, it gained eight and lost four, a +6.25 percentage point difference with a 95% interval from −6.25 to +20.31 when resampling the 16 roots. On board 811230035, the two alternatives completed settlement 42 and lost the original game. Stock passed up that site and won. On the four alternative futures all three policies had the same focal outcome, one win and three losses. Target completion and eventual wins can give opposite rankings even from the same decision. The small number of qualifying fresh boards and the mixed results on these archived hands leave the general benefit unresolved. [Grouped and paired results](fork.json)

Run `PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-routes-to-ten/discard/experiment.py check` from the repository root to check the frozen inputs, board journal identities and paired summaries.
