# Preserving a scoring hand after a seven

**Keep stock v8.** The three-arm screen found 16 opportunities across 96 fresh boards. Following the discard plan through the robber move raised completion of the named city, settlement or Longest Road edge from 12 to 15. Stock won 39 games and each experimental arm won 38. Neither met the predeclared gate for the reserved 128-board confirmation. [Frozen protocol](PROTOCOL.md) · [Paired results](screen-summary.json)

| Fresh-board outcome | Stock | Choose the retained hand | Choose the hand and follow through |
| --- | ---: | ---: | ---: |
| Wins, all 96 boards | 39 | 38 | 38 |
| Wins against three v8 peers, 48 boards | 14 | 14 | 14 |
| Wins in the mixed field, 48 boards | 25 | 24 | 24 |
| Hands able to pay for the named build immediately after discarding, of 16 | 13 | 16 | 16 |
| Could still pay at first own post-roll window, of 16 | 14 | 16 | 16 |
| Scored the named build by that turn, of 16 | 12 | 14 | 15 |

Each challenger lost one focal win against stock and gained zero. The paired difference was −1.04 percentage points, with a 95% board-bootstrap interval of −3.13 to 0.00. The two challengers returned the same focal win or loss on every board. The 16 targets comprised six cities, seven settlements and three roads that would claim the award. Of the 96 complete action and offer traces, 87 matched stock under the hand-only arm and 86 under follow-through. [Board journal](screen-games.jsonl.gz)

On fresh mixed board `811230035`, seat 1 had five points. Keeping one wood, one brick and three sheep preserved its target. Both experimental arms built settlement 42 and finished on seven. Stock retained two wood, one brick, one sheep and one ore, passed on that site in the target turn and won on ten. On board `811230061`, follow-through alone completed its planned award road on edge 6 at seven points. All three arms won. A third example, `811230025`, exercised the protected-finish guard. All arms won on the due turn, and the follow-through arm allowed the certified win to supersede its named city. The frozen summary's `no_own_window` fallback for the other arms on that board indicates an unset stop reason when the game ended during their own turn. The journal records that the window was reached. [Board journal](screen-games.jsonl.gz)

On the motivating archived mixed board `999342031`, the focal player had six points and a 3:1 port. Both experimental arms retained one wood and three sheep. Only follow-through exchanged the sheep for brick and built edge 15 to claim Longest Road. Stock finished with five points, hand-only with seven, and follow-through with seven. All three lost. The board was excluded from the screen. [Archived three-arm replay](archive.json)

Two additional matched futures at each of the first eight eligible screen roots produced 8/16 focal wins for stock and 9/16 for each experimental arm. Each challenger gained two wins and lost one against stock. The exact planned build was taken in 12/16 stock futures and 14/16 under either experimental arm. These continuations reuse eight decision positions from the screen. The full-board comparison remains the advancement test. [Natural continuation results](natural-summary.json) · [Matched futures](natural-games.jsonl.gz)

Independent replays verified the native scoring transition on every fresh scoring-build type and on the archived award road. Both verified award roads gained two points and changed the native Longest Road flag. The city and settlement each gained one point. [Native scoring checks](native-checks.json) · [Reproduction commands](REPRODUCE.md)
