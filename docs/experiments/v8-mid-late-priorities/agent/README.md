# When will another player finish?

In 64 stock v8 games, an opponent won before v8's next turn on 17 of 60 turns with an opposing leader at eight visible points and 14 of 27 turns with an opposing leader at nine. V8 sometimes could buy another turn. On six losing boards where it could have robbed the eventual winner and chose a different victim at least once, changing a single steal gave v8 another turn four times and the eventual win twice on the original chance tape. The six were selected using hindsight. On 64 fresh boards a public rule redirected seven steals, gained one win and lost two. The two losses both went to the player v8 would otherwise have robbed.

## The decision window

The 512 archived games produced 162 focal wins. V8 won 62/256 against three copies of the release and 100/256 against one copy, one ore-wheat-sheep specialist and one port specialist. In the 350 losses, v8 finished with seven actual points 66 times, eight points 56 times and nine points 48 times. Thus 170/350 losses ended at seven or more, including 104/350 at eight or nine. A final score alone cannot establish whether the player ever had a winning route. [Archived stock and challengers](../../v8-conditional-settlement/arena/confirmation-summary.json)

We recovered 1,034 ordinary focal end-turns on the first 64 boards. Every game matched the archived stock trace including its action and offer hash, dice, deck and final points. The peer field had 23 losses in 32 boards, the mixed field 18 losses in 32. The table counts end-turns, including earlier turns on the same boards. Each opponent win contributes once. The percentages describe these lineups and the turns in this sample.

| Highest visible rival score when v8 ends its turn | Opponent wins before v8's next turn | Observed rate |
| ---: | ---: | ---: |
| 0–5 | 0/702 | 0% |
| 6 | 2/118 | 1.7% |
| 7 | 8/127 | 6.3% |
| 8 | 17/60 | 28.3% |
| 9 | 14/27 | 51.9% |

The eventual winner was the sole public rival leader in 24/41 losses, tied for the lead in five and behind another rival in 12. In 28/41 they already held at least one hidden VP. Their actual score at the last focal end-turn was nine or higher in 26/41, including five who showed at most seven. The referee supplies these hidden labels only after the decision. Counts of unplayed development cards, played knights, visible points, public hand size and road lengths were observable at the decision. [Boundary observations](turns.jsonl.gz)

Fifteen rivals won by building a city, nine by building a settlement, nine by building a road, five by buying a development card and three by playing a Knight. Nine gained Longest Road during the final rotation and all nine won on the road placement. Five gained Largest Army in that rotation, including two who subsequently finished by another action. A model trained only on the last action would miss those two sequences. V8 itself faced at least two legal kinds of paid purchase on its final turn in 14/41 losses. Those menus establish an alternative to investigate, with subsequent hand use and final outcomes unmeasured for those alternatives. [Field and award counts](summary.json)

## What changing one robber move actually did

Ten of 41 losses had a focal robber move on v8's last turn. The eventual winner was a legal victim on all ten. V8 targeted them at least once in five games and skipped them at least once in six. One game contained two robber moves and contributed to both counts. In two of the six skipped cases the player could change victims on the same hex. In four, it had to change the blocked hex and the victim together.

The forks use the first skipped move in each qualifying game, one chance tape per root, and ordinary play in every later decision. The new victim is the original winner, chosen with hindsight. When the original hex cannot reach them, the alternative uses the highest public v8 robber utility among their hexes. A changed tile can affect an entire table's subsequent production. [Matched branches](forks.json)

| Board | Field | Original → alternate victim, visible VP at decision | Hex | Stock end → branch end, turn | Did v8 get another turn? | Branch winner |
| --- | --- | --- | --- | --- | --- | --- |
| 999342031 | Mixed | Seat 0 (4) → seat 2 (7) | 1 → 1 | 108 → 108 | No | Same rival |
| 999342043 | Mixed | Seat 0 (7) → seat 3 (7) | 15 → 3 | 69 → 73 | Yes | Same rival |
| 999342046 | Peers | Seat 2 (8) → seat 0 (8) | 9 → 14 | 90 → 90 | No | Same rival |
| 999342052 | Peers | Seat 3 (6) → seat 0 (5) | 3 → 8 | 58 → 66 | Yes | Same rival |
| 999342056 | Peers | Seat 3 (4) → seat 1 (9) | 14 → 7 | 59 → 70 | Yes | **V8** |
| 999342059 | Mixed | Seat 0 (5) → seat 3 (8) | 8 → 8 | 77 → 83 | Yes | **V8** |

On 999342056, seat 1 showed nine, held eight resource cards and was next to play. V8 originally chose a four-point victim and seat 1 won with a city on the following turn. On 999342059, v8 could target the only eight-point rival without changing tile 8. That rival showed four development cards while the five-point stock victim showed none. The baseline ended with the rival buying a development card. Both cases had public evidence for a different target before the result was known.

Board 999342052 illustrates the limits of targeting by visible score or assuming a delay converts into a win. Seat 0 showed five points and four development cards, with another rival showing six. The referee revealed that all four were VP cards. Changing targets delayed seat 0 by eight table turns, but seat 0 still won. A public estimator would assign uncertainty to those four cards.

## What survived a fresh test

We froze a public rule after the six hindsight forks, then replayed the next 64 boards, with 32 peers and 32 mixed. It could change one steal per game when a sole rival leader at eight or more visible points was at least two points ahead of the stock victim. It kept the same hex whenever possible. Changing hex required a leader with at least nine visible points who would play immediately after v8. All 64 stock games reproduced their original action and offer traces. [Frozen public rule](SCREEN.md) · [Discovery screen journal](screen.json)

| Field | Focal robber moves | Games with a public score gap | Games with eligible change | Stock → rule wins | Gains / losses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Peers | 149 | 6 | 4 | 7/32 → 6/32 | 0 / 1 |
| Mixed | 145 | 3 | 3 | 13/32 → 13/32 | 1 / 1 |
| Combined | 294 | 9 | 7 | 20/64 → 19/64 | 1 / 2 |

All seven changes kept the original hex. The cross-hex exception had no exposure. Only three of the seven new targets won the stock game, each before v8's next turn. In the alternate branches the targeted rival still won before v8's next turn once. Across all seven stock games the original victim never won, but in both games where the intervention cost v8 the win, that original victim became the branch winner. The paired focal win difference was −1.56 percentage points with a 95% field-and-seat-stratified board bootstrap interval of [−6.25, +3.13]. The test gives no basis for promoting the rule.

- **One gain, mixed board 999342069.** V8 and the next player each showed eight VP. Switching victims on hex 3 from a five-point player to that rival changed a loss on turn 81 into a focal win on turn 84.
- **One loss, peer board 999342106.** On turn 75 seat 3 showed nine VP, zero development cards and one resource. Seat 0 showed seven VP, two development cards and three resources. Stock took from seat 0 and v8 won on turn 79. Switching to seat 3 on the same hex let seat 0 win on turn 78, before v8 returned. The second regression, mixed board 999342089, also handed the game to the player whom v8 originally robbed.

The next comparison should estimate each rival's public chance of a near-term finish and the focal player's chance of converting the stolen card into a finish. Compare all exact victim and tile alternatives on naturally occurring disagreements. Score whole-game focal wins alongside extra turns, wins conceded to a third player and stays of execution that never convert. The earlier fixed-tile victim experiment also saw focal scoring improve in selected branches, while the root rival's combined before-next-turn win count was unchanged. Earlier award-defense trials found few new Largest Army emergency plays and a cost to routine Longest Road buffers. [Earlier victim forks](../../catan-short-pivot-wave-2026-12-02/ROBBER-VICTIM.md) · [Longest Road defense](../../catan-multi-plan-wave-2026-12-02/ROAD-DEFENSE.md) · [Largest Army defense](../../catan-multi-plan-wave-2026-12-02/ARMY-DEFENSE.md)

## Reproduction

From the repository root, use the existing virtual environment and set `PYTHONPATH=src:.`. `audit.py run` regenerates the 64 full observation traces. `audit.py score` verifies their checksum and summary, and `audit.py replay` also reproduces the first peer and mixed boards. `forks.py run` generates the six alternative branches, and `forks.py verify` repeats all six. `screen.py run` runs the disjoint discovery boards, and `screen.py score` recomputes the paired report. Each script lives in this directory. [Measurement protocol](PROTOCOL.md) · [Public rule and screen protocol](SCREEN.md)
