# Choosing a city, a settlement route or Longest Road

**Keep released v8.** Five experimental players faced stock on **192 distinct fresh boards**. Their actions changed five game histories. Four changes cost a focal win, and the fifth changed play in a game both players lost. None met the advance criteria for its independent 64-board reserve. The most informative loss came when both players acquired the same settlement and kept Longest Road, but reversing the purchase order let a rival reach ten first. [Audited whole-game results](scoreboard.json) · [Purchase-by-purchase replay](purchases/switch-delivery.json)

| Experimental decision | Fresh boards | Stock wins | Experimental wins | Changed games | Wins gained / lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Choose a road by its exposure to rival replies | 48 | 19 | 19 | 0 | 0 / 0 |
| Choose between a city, settlement or road award before the first payment | 48 | 14 | 11 | 3 | 0 / 3 |
| Tighten the road forecast using the public bank ledger | 32 | 6 | 6 | 1 | 0 / 0 |
| Search for a fully paid three- or four-road claim | 32 | 15 | 15 | 0 | 0 / 0 |
| Compare two award roads through five more rounds of public simulation | 32 | 10 | 9 | 1 | 0 / 1 |

The paired 95% intervals for the win-rate changes were −12.50 to 0.00 percentage points for the purchase chooser and −9.38 to 0.00 for five-round search. These small samples leave uncertainty about rare tactical gains. In a 32-board panel with no winner changes, the one-sided 95% upper bound on the probability of a changed focal outcome is 8.94%. The fields contain simulated opponents. These experiments give no win-rate estimate against human tournament entrants. [Board assignments, field breakdowns and intervals](scoreboard.json)

The previous v8 experiment found a player holding enough cards to buy either a city or a road and its intended settlement on one turn. The city won the original game. This study tests that choice before the first payment, tests which equally scoring road leaves a useful reply to an opponent, and examines a four-road purchase from a recorded league game. All policy comparisons start from the ordinary released planner. The peer field uses three copies of v8. The mixed field uses v8 and the ore/wheat/sheep and port specialists. Each pair shares its layout, seat, development deck and turn-indexed dice and steals. [Previous exact purchase comparison](../v8-tactical-decisions/followthrough/README.md) · [Design and criteria](PROTOCOL.md)

## What the championship and league games show

In 105 TwoSheep Season 35 Division 1 games, the records show 67 changes in the announced Longest Road owner. After 47 of them, the displaced player had at least one more turn. On that first response turn, 23 built a road and 14 reclaimed the award. The prior owner eventually reclaimed it after 22 of the 67 transfers. Those are repeated events across 44 games. The championship logs identify the seat and the purchase type. The hand and later edge coordinates needed to enumerate alternatives come from a separate four-player league corpus. [Championship transfers and source coverage](humans/README.md)

Among 11 league turns where the hand could fund either a city or a one-road expansion, the players took the city seven times and the newly connected settlement once. In `s2-league5-game1`, the human could upgrade a stronger production site after two exchanges. On turn 71 of `s2-league1-game1`, seat 1 could build a city, or buy road 1 and settle at 1. All 11 decisions come after an earlier ambiguous private event in the normalized replay. [Exact public hands and legal continuations](humans/decisions.json)

At the actual recorded decision, the purchase player and stock made the same first move on all eleven turns. The recorded human first action matched on four of the ten turns with a single comparable action. They measure the first move and do not identify which subsequent turn sequence would have been best. [Full snapshot choices by player and split](human-choices.json)

Playing that league position forward changed the interpretation of v8’s first move. On eight worlds sampled from the recorded public information, stock v8 played a Knight first and won on that turn in six. In five it built road 1, settled at 1 and still took Longest Road that same turn. Forcing the human’s first four paid roads reached ten immediately in three of eight. All four tested strategies eventually won all eight simulated games. This is one selected position against simulated opponents. [Knight, settlement and road continuations](human-fork/README.md)

## Changes to the players

- **Award-road choice.** For each edge that earns the same two points, examine rival road extensions and legal settlement cuts. Price the focal player's responses, including holding, reclaiming, settling and upgrading, on common dice sequences. A second version uses the resource ledger and legal trade menu to tighten the estimate of stock at the bank. [Implementation, prices and replays](award/README.md)
- **Purchase choice.** At the first build or exchange in a funded route, compare what the same hand can buy. Carry forward leftover cards, income, ports, potential follow-up scores and vulnerability to a rival's next road. If the player changes plans, each payment and build must still be legal when it acts. [Purchase policy](purchases/README.md)
- **Multi-road claim.** Search for a guaranteed current-turn award using three or four paid roads. Check every placement and the two-point gain, preserve stock's certified finishes, and stop the route if its assumptions no longer hold. [Multi-road claim](claim/README.md)
- **Five-round road search.** When the earlier site-directed policy and stock favor different edges for the same award, construct four possible worlds from the acting player's information. Play both edges against ordinary v8 through the fifth later own turn or a game finish. Choose the new edge only if its average advantage over stock reaches half a visible point. [Public search design](search/PROTOCOL.md)

On the earlier city-versus-settlement position, the purchase player compared three affordable routes. It expected road 65 and settlement 48 to reach the next point sooner. Across two other dice sequences, one favored the site over those turns and both routes finished the other at eight. [Exact public comparison](purchases/anchor.json) · [Native purchase receipts](purchases/anchor-delivery.json)

On fresh boards, each of the purchase agent’s three departures displaced a settlement v8 could already place. On board 811352001 it paid two wheat to connect and settle at 45 instead of settling at 47. It led its stock counterpart eight points to six on turn 62, lost the award on 63 and finished at nine. On 811352004 it used three brick to fund a city at 10 instead of settling at 30. It took the award on turn 44, lost it on 45 and finished at nine. All three alternative purchases completed. On three other futures per position for the first two cases, both branches lost all six. [Fresh matched games and alternate futures](purchases/README.md)

Board 811352005 isolates purchase order. V8 settled at 23 on turn 52 and took Longest Road on 60. The experimental player reversed the order, taking the award for six immediate points before settling at 23. Both branches held the title and reached seven points on turn 60. The contender kept the title through the finish, but a rival won on turn 70. V8 won its game on turn 96. [Complete native purchase and ownership timelines](purchases/switch-delivery.json)

The later difference was traceable to the development deck. The first 11 rival decisions matched. At decision time the planner could observe card purchases and consider the probability that an opponent already held a point. [Paired rival decisions, card recipients and finish](purchases/rival-reply.json)

On board 811355027, two four-road sequences both reached nine and won on the original rolls. On two further shared futures the sequence beginning with road 10 won twice and stock’s road 61 won once. The candidate preserved stock at the original decision. [First moves, exact edge sequences and winners](claim/protected-case.json)

## How far ahead the road choice mattered

Both edges immediately earned the same two points on all 19 archived disagreement positions. We replayed four new matched dice and theft sequences from each. One round later, the two edges still had identical award ownership and target attainment in all 76 pairs. Choosing an edge by the visible score lead on the fifth later own turn of three other continuations yielded 31 wins on the withheld futures versus 28 for stock. All three gains came from two boards. Always taking the site-directed edge won 35/76 on these selected positions, with 12 gains and five losses. These simulated futures shared the position's actual hands and deck. [Method, held-out results and limitations](horizon/README.md)

The playable five-round search encountered two qualifying decisions in its 32 fresh games. Its four sampled worlds per decision all reconstructed successfully. It changed one road, choosing edge 39 toward settlement 31 on board 811361011. Both actual branches held Longest Road, settled at 30 on turn 51 and left 31 empty. Stock also built settlement 24 and won. The changed player finished at seven. One sampled stock continuation had already lost at the cutoff while the alternative was still four points behind. That pair alone contributed six points to the sum used to form the mean advantage of 2.5. Four worlds and a fixed stopping turn made surviving longer valuable even when both sampled paths were behind. On the four selected older decisions, the same search gained one stock loss and gave back one stock win. [Native public search and actual outcomes](search/README.md)

The forecasts also missed the opponent’s ability to close the site. Three of the four simulated edge-39 branches built settlement 31. A follow-up can vary each independently and measure who reaches the disputed vertex first. [Predicted and actual destinations](search/screen-games.jsonl.gz)

## What to test next

At the first purchase where two scoring plans are affordable, play each through the rest of the current turn, including Knights, steals, exchanges and successive paid roads. City 10 is a concrete regression case. The short forecast left two wood and two brick unused and stopped at six points. V8 actually spent those cards on roads 39 and 40, reached eight with Longest Road and lost the title on the next turn. A predictor of later play should first reproduce the current turn when given the observed continuation. [Actual and projected purchases](purchases/README.md)

Then predict which seat reaches ten first and check the prediction on held-out games. Include what each rival can buy after the focal move, which trade the rival can now make and whether either side needs a steal or development draw. A human first-action match, a funded settlement and a durable road title can each be measured alongside the actual winner. [Decision coverage](purchases/opportunities.json) · [Tournament decisions](humans/README.md)

For road search, carry the acting player’s live public planning memory into both branches. Record the rival’s probability of occupying each vertex that would close the intended destination. Validate that probability against the eventual occupant and time of settlement on independent positions. Test additional sampled deals only after checking whether the simulated opponents reproduce observed response rates. The current four-deal search fully reconstructed its two fresh positions and still missed the blocking settlement. [Five-turn search](search/README.md)

## Reproduction

The runner makes a temporary checkout of gameplay revision `262e7104`, restores the prior tactical inputs from `a0d5f6c8` and loads the public world sampler from `8e53e2ef` for the two studies that use it. It uses the project interpreter, runs the studies in parallel and verifies the paired journals. The screen and reserve manifests contain 512 distinct layouts, all distinct from the 6,578 previously published layouts audited at `0670d428`. The 19 archived decision positions are excluded from the fresh performance panels. [Parallel runner](run.py) · [Layout and outcome audit](audit.py)

```sh
.venv/bin/python docs/experiments/v8-road-continuations/run.py check
.venv/bin/python docs/experiments/v8-road-continuations/run.py run --jobs 3 --workers 2
```
