# Replaying both fresh Army purchase disagreements to greater depth

**Buying before settling helped on the takeover board.** At vertex 39, the Army rule won 20 of the 24 additional futures against 16 for the released settlement choice. The original eight had tied 4–4. Across all 32 it won **24 versus 20**, a paired gain of **12.5 percentage points** (fixed-position 95% interval **−6.25 to +31.25**). It held Army at the four-turn deadline **23 times against eight**, and saw a rival finish by that deadline **twice against 11 times**. Across both positions the Army rule won 26/64 versus 23/64. The pooled fixed-position interval for the +4.69-point gain was **−6.25 to +15.63**. [Native game records](extra.jsonl.gz) · [Complete scores, outcome counts and intervals](results.json)

The following entries show Army rule / released pricer. A claim means the focal player acquired Army on or before the four-own-turn deadline. Both positions began with the focal player outside the award. The recorded number of Knights is the number of development card draws that were Knights when the card was bought immediately.

| Board, candidate purchase | Matched futures | First-card Knights | Wins | Army claims by four | Holds Army at finish | Built city by four | Rival won by four | Reached exact site by four |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 998614025, buy | Additional 24 | 14 | 20 / 16 | 18 / 7 | 17 / 7 | 7 / 9 | 1 / 7 | 19 / 24 |
| 998614025, buy | All 32 | 18 | 24 / 20 | 23 / 8 | 22 / 8 | 9 / 15 | 2 / 11 | 25 / 32 |
| 998614014, settle | Additional 24 | 11 | 2 / 3 | 0 / 0 | 0 / 3 | 13 / 10 | 14 / 10 | 24 / 16 |
| 998614014, settle | All 32 | 16 | 2 / 3 | 0 / 3 | 0 / 6 | 15 / 12 | 19 / 17 | 32 / 22 |

On the takeover board, buying gained seven wins and lost three in the 32 pairs. It claimed Army in **18/18** matched futures where the first card was a Knight, against **2/18** when settling. It won **16/18 versus 11/18** in those Knight futures. Across the other 14 card faces the comparison was **8/14 versus 9/14**. The actual Knight share (18/32) exceeded the public estimate of 40%. At the other vertex, settling gained one win and lost two for a paired **−3.13 points** (95% interval **−12.50 to +6.25**). [Breakdown by first face, time to Army or city, and winner flips](results.json)

In new future 10 at vertex 39, buying on turn 62 drew a Knight. On turn 66 the player took Army away from the seven-point rival and built the named settlement. Upgrading vertex 39 to a city won the game on turn 78. With the same chance sequence and immediate settlement on turn 62, the rival kept Army and won on turn 76. The focal player finished on seven. This was the first added future where a Knight purchase turned a paired loss into a win. [Paired event sequence](extra.jsonl.gz)

## Sample and forecast

These are the only two of 54 eligible positions in the separate 128-board position screen where the frozen purchase rules disagreed. They were selected using their public quotes. We assigned 24 more future chance sequences per position before inspecting the original eight outcomes. The original four-player hidden state and planning memory were kept at both roots. Only future dice, steals and the remaining deck order were varied. Native scoring and award traces run to an actual win. [Registered method](PROTOCOL.md) · [Exact boards, seeds and source identities](freeze.json) · [Original position study](../positions/README.md)

The candidate buys at **vertex 39, turn 62, board 998614025**. Both the focal player and the seven-visible-point leader have played three Knights. The leader already owns Army. Neither has a known unplayed Knight and the focal player holds one private victory point. The released pricer would settle. Conditional on drawing a Knight, the challenger projected a 100% chance of an Army takeover by four own turns, 93.8% ownership at that checkpoint, and 81.3% chance of a first city. For settling then buying it projected 78.1%, 78.1% and 87.5%, respectively. Its blind Knight probability was 40.0%.

The candidate settles **vertex 36, turn 45, board 998614014**. Army is open, both the four-point focal player and a rival have two played Knights, and a different rival leads with eight visible points. The released pricer would buy the card. The challenger's public Knight probability was 47.4%. If a Knight arrived, its projected chances of holding Army at four were 53.1% for buying now and 46.9% for buying after settling. Either way, it forecast a 65.6% risk of losing within four turns. [Frozen public position quotes](../positions/quotes.jsonl.gz)

The confidence intervals here keep the two complete states fixed and resample future outcomes in pairs. They quantify how sensitive these move comparisons are to future chance on these particular boards. Conditioning the matched pair on the card-first branch drawing a Knight determines which face would be available immediately. A player who settled first may never draw that same card. Event times count individual players' turns; the four-own-turn threshold spans the current turn and 16 further table turns.

From the repository root, use the locked project environment.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:.
.venv/bin/python docs/experiments/largest-army-race/depth/collect.py play
.venv/bin/python docs/experiments/largest-army-race/depth/collect.py verify
.venv/bin/python docs/experiments/largest-army-race/depth/score_depth.py verify
```
