# How tournament players reached Largest Army

The player's second Knight marked very different races depending on the other seats. On 102 occasions, every rival had played fewer than two Knights. Those players went on to claim Largest Army **79 times (77.5%)**. When at least one rival already had two or more, the corresponding figure was **28/118 (23.7%)**. When another player already held the award, **3/57 (5.3%)** eventually took it. Each player contributes at most one second-Knight observation per game. The 220 player observations come from 105 Season 35 Division 1 games. [Counts and source identity](summary.json)

| Public position at the second Knight | Players | Claimed within four more own turns | Ever claimed | Built a city within four own turns | Won the game |
| --- | ---: | ---: | ---: | ---: | ---: |
| Every rival below two Knights | 102 | 63 | 79 | 38 | 31 |
| At least one rival at two or more | 118 | 24 | 28 | 43 | 27 |
| Of those, another seat already held Army | 57 | 3 | 3 | 23 | 12 |

Army appeared in 93 of 105 games. It changed hands in 14 of those 93. The first holder won **34/93**, the final holder won **41/93**, and the winning player took the award on the winning turn in nine games. In **46 games**, one player claimed Army and kept it through the end while someone else won. These are observed player choices in games of different lengths. The ratios cannot isolate the effect of buying a card at an earlier decision. [All 105 timelines](games.jsonl.gz)

### Does the rival count help predict an Army claim?

In a secondary check, each player's prediction used the other 104 games for training. The outcome was an Army claim within four subsequent own turns after the second Knight, achieved on **87/220** occasions. The comparison already knew the regular turn and how many other development cards the player still held. Adding whether a rival was level on Knights or already held Army reduced mean Brier score from **0.2107 to 0.1931** and log loss from **0.6116 to 0.5674**. The Brier difference was **−0.0176** (95% whole-game bootstrap interval **−0.0287 to −0.0061**). Lower values mean better probability forecasts. [Held-out predictions](forecast.json)

The forecast uses frequency tables with progressively more information. Group regular turns in blocks of 16, pool turn 65 and later, and cap the count of held cards at two. Shrink each subgroup estimate toward its parent with eight prior observations. A game ending before a player claims the award counts as no claim. The paired interval resamples whole games' held-out prediction losses. The categories were selected during analysis of this league, and the interval conditions on the fitted predictions. This checks the public race signal within one tournament population. [Forecast and scoring code](forecast.py)

## The brick-port game in the viewer

The port player (seat 1) played a Knight on regular turn 17. Seat 2 played a first Knight and built a city on turn 22, then played a second Knight on turn 30. Seat 1 caught up on turn 33. Seat 2 built another city on turn 34. On turn 50, seat 2 played the third Knight, claimed Largest Army and built a third city. Seat 2 won with a fourth city on turn 62. The port player finished with six points. On this board Army and cities appeared in the same winning economy, and five of seat 2's own turns separated Knights two and three. [Tournament replay](https://twosheep.io/replay/-NplKRxD_JeajiKo7I-h) · [Local archive and board](../../tournament-replays-2026-12-02/RESULT.md)

![Cumulative Knights and cities for the brick-port player and the eventual winner, shown by regular turn](brick-port.png)

The recount starts at the first regular turn, includes pre-roll Knight plays, distinguishes ties from transfers and checks every awarded Knight against a second source reconstruction. Cities and awards on the same turn retain the source event order. A city already built when the second Knight was played is excluded from the follow-up. Hidden card identities, discarded alternatives and later building locations are unavailable in this archive. [Recount](study.py)

```sh
PYTHONPATH=src:. .venv/bin/python docs/experiments/largest-army-race/tournament/study.py verify
PYTHONPATH=src:. .venv/bin/python docs/experiments/largest-army-race/tournament/forecast.py verify
```
