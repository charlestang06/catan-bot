# Does choosing the road to two settlement sites help?

Across eight positions where stock v8 missed a road that opened one settlement site and preserved another, choosing that road led v8 to build **both exact sites in 24 of 64 continuations**, up from **11 of 64** with its original road. It won **22 of 64**, down from **25 of 64**. Two stock losses became wins and five stock wins became losses. Changing the edge improved delivery of the pair without improving the observed win count in either field. [Frozen roots and seeds](freeze.json) · [Scored results](summary.json)

Each entry below shows **stock / alternative** counts. “New” is the exact vertex opened by the alternative edge. “Retained” is the exact site already connected at the split and still available after a projected settlement on the new vertex. We tracked those same vertices on both branches. The early window includes the remainder of the road turn and the next two focal turns.

| Field | Root positions | Futures per arm | Wins | Early new | Early retained | Early both | Eventual new | Eventual retained | Eventual both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Three v8 peers | 3 | 24 | 2 / 1 | 1 / 3 | 12 / 4 | 0 / 1 | 11 / 11 | 15 / 11 | 4 / 9 |
| One v8 and two specialists | 5 | 40 | 23 / 21 | 0 / 8 | 9 / 12 | 0 / 4 | 8 / 19 | 18 / 20 | 7 / 15 |
| Both fields | 8 | 64 | 25 / 22 | 1 / 11 | 21 / 16 | 0 / 5 | 19 / 30 | 33 / 31 | 11 / 24 |

Seven of the thirteen additional eventual pair completions came from board **998941017**. On turn 26, redirecting the road from edge 68 to 55 connected vertex 42 and kept vertex 23 available. The agent acquired both in seven of eight futures, up from zero, but won five of eight, down from eight. On board **998941007**, both choices won all eight futures without ever acquiring either site. These continuations measure how well the board objective translated into winning from each selected position. [Full paired continuations](futures.jsonl.gz)

| Original board | Field | Wins | Early new | Early retained | Early both | Eventual new | Eventual retained | Eventual both |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 998941000 | Peers | 1 / 0 | 1 / 2 | 0 / 2 | 0 / 1 | 7 / 3 | 1 / 4 | 1 / 2 |
| 998941007 | Mixed | 8 / 8 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 998941009 | Mixed | 1 / 1 | 0 / 1 | 0 / 0 | 0 / 0 | 0 / 1 | 0 / 0 | 0 / 0 |
| 998941017 | Mixed | 8 / 5 | 0 / 1 | 3 / 6 | 0 / 1 | 0 / 7 | 8 / 8 | 0 / 7 |
| 998941024 | Peers | 0 / 0 | 0 / 0 | 8 / 0 | 0 / 0 | 0 / 0 | 8 / 0 | 0 / 0 |
| 998941043 | Mixed | 5 / 6 | 0 / 6 | 5 / 3 | 0 / 3 | 7 / 8 | 6 / 5 | 6 / 5 |
| 998941048 | Peers | 1 / 1 | 0 / 1 | 4 / 2 | 0 / 0 | 4 / 8 | 6 / 7 | 3 / 7 |
| 998941057 | Mixed | 1 / 1 | 0 / 0 | 1 / 3 | 0 / 0 | 1 / 3 | 4 / 7 | 1 / 3 |

## Design and reproduction

This post hoc diagnostic took the first miss from each affected board in the original stock road audit. All eight positions lacked a directly funded settlement after the road. Before running any future, we locked the eligible alternative with the lowest edge ID, then the lowest ordered site pair safe from direct rival denial. Each branch used a copy of the exact pre-action match, including v8's planner and trade memory after it chose the stock road. Only the road was forced. Eight new chance seeds per board supplied paired dice, indexed steals and a common remaining development deck. The runner reproduced the complete eight original road journals, incoming legal menus, full action/offer hashes and scores. [Protocol](PROTOCOL.md) · [Runner](study.py)

With eight selected board positions, these results do not estimate how a road policy would perform from setup. All eight original positions and all 64 paired futures are included.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
script=docs/experiments/v8-expansion-choice/road-opportunities/forks/study.py
.venv/bin/python "$script" score
.venv/bin/python "$script" run
```
