# Settling now or buying a development card

On 20 of 48 fresh boards, v8 faced a genuine choice between a legal settlement and a legal development card when its hand could fund only one directly. It settled on all 20. In 18 cases it had already named that exact vertex. All three opponents used stock v8 with learned trade pricing. [Enrollment and chance design](PROTOCOL.md) · [Public positions and outcomes](boards.jsonl.gz)

From these 20 positions we played each purchase under four matched futures, then gave every subsequent move back to v8. The focal player won **23 of 80** continuations with the settlement first and **27 of 80** with the card first. Settling gained six wins and lost ten across the pairs. The difference for settlement first was **−5.0 percentage points**, with a descriptive 95% whole-board interval of **−13.75 to +3.75**. Neither arm bought the other option on the same turn in any continuation. [Scored outcomes](summary.json)

The choice differed by position. On board 997431037, seat one could settle its intended vertex 5 or buy a card on turn 15. Settling won three of four futures and buying the card won one. On board 997431002, seat two could settle vertex 24 or buy a card on turn 28. Settling won one of four and buying the card won three. With four futures per root, those examples can suggest features to study but cannot establish which action is best on either board. Across the 20 roots, the card had the higher observed win count on six boards and the settlement on two. Twelve tied.

Each fork preserves the simulator's actual hands, trade history and planner memory at the root. Both arms draw from the same newly shuffled remaining development deck within a future and use the same indexed dice and steals. The players see only their normal observations. Four futures from one position share that board and its hidden hands. The interval resamples the 20 boards. The subsequent [once-per-game study](full-games/README.md) evaluates the choice on whole games from fresh starts.

To reproduce the 48-board screen and all eligible continuations, run from the repository root with the locked environment.

```sh
PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-expansion-choice/card-forks/study.py run
PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-expansion-choice/card-forks/study.py score
```
