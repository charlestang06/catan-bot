# What followed an Army takeover in championship games

Across 105 Division 1 championship replays, Largest Army moved from one player to another 17 times in 14 games. **The new holder eventually won eight times, a player outside the exchange won eight times, and the displaced holder won once.** Three games each contributed two exchanges. The counts describe transfer events and their eventual winners. They do not identify which alternative purchase would have won. [Public archive](../../tournament-replays-2026-12-02/RESULT.md) · [Counts](summary.json)

| First public purchase after a transfer | Transfers |
| --- | ---: |
| City | 5 |
| Development card | 5 |
| Road | 3 |
| Settlement | 2 |
| No purchase before the cutoff | 2 |

The window runs from the award event through the end of the second subsequent own turn, or until the game ends. Within it the first scoring building was a city seven times and a settlement four times. Six recipients built neither. After only seven of the 17 transfers did the game continue as far as that recipient's second subsequent turn. Development purchases include hidden cards of unknown type. [All purchases and winning seats by event](claims.jsonl.gz)

- In one game seat 3 took Army from seat 2 on turn 43. That put it on six visible points, one ahead of seat 4. It built a city that turn, added a settlement on turn 47 and another city on its winning turn 51. [Championship replay](https://twosheep.io/replay/-NrdvChWHnQMGQ3PFL0S)
- In another, seat 1 took Army from seat 2 and **also built a city on the takeover turn**, turn 73. The transfer put seat 1 on six visible points while seat 3 already showed eight. Seat 3 built a city and won on turn 75, before the new holder had another turn. [Championship replay](https://twosheep.io/replay/-NpeqJghmSQiMe2HkQTQ)
- In a third, seat 2 took Army from seat 1 and settled immediately on turn 66. Seat 1 retook Army on turn 73. Seat 3 won on turn 83. [Championship replay](https://twosheep.io/replay/-Nrq9cVho-e9C795F0Qz)

Those sequences motivate forecasting the finish of all four seats. The public archive identifies the building type and event order. It provides no comparison of alternative moves from the same hands and board. The separate simulator forks make that comparison. From the repository root run `.venv/bin/python docs/experiments/army-purchase-continuations/tournament/study.py verify` to recount the archive.
