# Seat 1 reached the brick port in the selected championship game

The selected position is Season 35 Division 1 game `-NplKRxD_JeajiKo7I-h`. Seat 1 placed its first road toward the brick port on the 8 brick coast. After all eight picks, the far end of that harbor at (0, 8) remained clear. The near end at (1, 7) was adjacent to the player's first settlement and therefore permanently unavailable for a second settlement. The observed road left one more edge to the far endpoint. The viewer calls the observed opening road 66 and the inland alternative 58. In the native engine these are edges 41 and 13. The harbor settlement is native vertex 33 and the final connector is edge 42. Both reconstructions replay all 16 legal setup actions. [Archived tournament game](../../tournament-replays-2026-12-02/data/champs-s35-d1.jsonl.gz) · [Reconstruction and geometry checks](study.py)

| Public event | What seat 1 did |
| ---: | --- |
| 69 | Bought a development card, its first post-setup purchase. Both starting roads ended next to starting settlements, so the player had no legal connected settlement at that point. |
| 88–89 | Traded four sheep for one brick at the bank, then built a road. |
| 110, 116 | Played a Knight, then built its first post-setup settlement. |
| 139–142 | Built another road, traded two sheep to another player for wood, traded two brick to the bank for wheat, and built a second settlement. |
| 167–168 and 218–219 | Twice traded two brick for ore at the bank, buying a development card immediately after each exchange. |

The trade at event 141 proves the player already owned the 2:1 brick port. Its only post-setup settlement before that trade was at event 116. Of the two possible port endpoints only (0, 8) was legal. Together these facts identify the player's exact first settlement, even though the public build event omits the vertex. The player finished on six points. Seat 2 won with ten. The recorded first card therefore illustrates what a player can buy **while building toward** a site. The simulator tests the separate decision that arises **once the site is legal and affordable**. [Public event numbers and scores](summary.json) · [Tournament archive coverage](../../tournament-replays-2026-12-02/RESULT.md)

## Replaying the opening

We also asked the released planners for their opening road with the human's first settlement fixed and the other seven picks still unknown. V8 selected the human's harbor road and nominated the exact vertex 33. The older v6 opening selected the inland edge. With the first settlement free, both preferred another starting vertex. Run the study's `opening` command to reproduce those choices. [Opening decision check](study.py)

With the remaining human draft fixed, we played 32 matched futures on the exact board for each opening road and purchase policy. All opponents used released v8. Its ordinary move selection secured the harbor 29 times after edge 66 and once after the inland edge. It used the 2:1 brick discount in 25 games after edge 66 and zero after the inland edge. Opening toward the harbor converted six losses into wins and seven wins into losses. [Per-future purchases, winners and chance records](games.jsonl.gz)

| Opening road and focal purchase policy | Exact brick port secured | Games using the discounted brick rate | Wins |
| --- | ---: | ---: | ---: |
| Observed harbor road, stock v8 | 29/32 | 25/32 | 12/32 |
| Inland road, stock v8 | 1/32 | 0/32 | 13/32 |
| Observed harbor road, buy the first eligible card | 29/32 | 21/32 | 11/32 |
| Inland road, buy the first eligible card | 2/32 | 1/32 | 13/32 |

After the harbor opening, buying a card changed 17 games and specifically deferred the harbor itself six times. The player eventually bought that exact harbor in all six. Across the 32 harbor futures it secured the port on exactly the same 29 tapes under either purchase policy. This is evidence about one board's opening geometry and purchase sequence with simulated opponents. A rival making different draft picks could change the result.

The counts include all 128 continuations. The programs start with fresh planner memory after the forced human draft. They match starting resources, shuffled decks, dice and indexed steals, verify all actions against the live menus, and check the four final scores against the native engine. From the repository root, run `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. .venv/bin/python docs/experiments/v8-conditional-settlement/brick-port/study.py replay` to rescore all games and replay the four continuations on the first tape. [Predeclared choices and chance seeds](PROTOCOL.md)
