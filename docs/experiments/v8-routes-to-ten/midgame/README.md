# Midgame routes through ten points

**Keep released v8.** The terminal-value planner tied stock at 20/80. The earlier fast-route rule gained four wins on that panel and then tied stock at 28/96 in its independently registered replication. The 105 championship games show a strong association between the score at which Longest Road is taken and what happens next. [Independent simulator comparison](fast-replication-summary.json) · [Tournament recount](human-continuation.json)

The experiment compares the released v8 planner, the earlier planner that races to two more points and a new planner that also values what those points leave on the board. The two route planners share the same live guardrails and exact target follow-through. The new one projects future upgrades, settlements, road awards, resource income and port exchanges through ten points. A distinct board and the same chance tape are used for the three full games in each assignment. [Frozen specification](PROTOCOL.md) · [Policy](route_value.py) · [Schedule, input hashes and baseline](freeze.json)

## Full games on 80 fresh boards

Stock and the planner that values the position through ten both won 20/80. The extended evaluation changed ten games, turning two stock losses into wins and two wins into losses. The paired difference was 0.00 percentage points (95% interval −5.00 to +5.00). It missed the frozen gate for its reserved 96 boards. The earlier fastest-two-point planner won 24/80, with four gains and zero losses. Its four-win advantage in this panel was +5.00 percentage points (95% interval +1.25 to +10.00). Only four games reversed their focal outcome for the fastest control. Its exact one-sided paired sign p-value was 0.0625. The terminal planner was −5.00 points against that comparator (−12.50 to +1.25). Forty-three of 80 boards presented an eligible comparison of routes. [Full-game counts and paired intervals](screen-summary.json) · [Matched actions, scored routes and realized winners](screen-games.jsonl.gz)

| Field | Boards | Stock wins | Fastest two points | Value through ten |
| --- | ---: | ---: | ---: | ---: |
| Three other v8 seats | 40 | 8 | 10 | 8 |
| V8 and two specialists | 40 | 12 | 14 | 12 |

Every one of the fastest policy's 14 changes selected a Longest Road route. It finished eleven exact routes within three additional own turns, compared with three for stock on the same positions. The terminal policy chose five settlement-then-city plans, one two-city plan and four Road plans. It reached its exact target on 4/10 versus 1/10 for stock, and gained any two points on 9/10 versus 8/10 for stock. A controller can gain two points by a different purchase than the one the forecast valued.

On `811260029`, either road 34 or road 30 gave seat 2 Longest Road immediately on turn 36. Both positions had the same modeled production and ports. The planner chose road 30, projecting a finish one own turn sooner via settlement 26. That road was its only override. Stock then settled vertex 24 and built road 31 on turn 56, settled vertex 26 on turn 60, and won with Largest Army on turn 72. With its original road 34, stock settled vertex 24 earlier, on turn 40, and finished with six when seat 1 won on turn 63. [Verified settlements, scoring moves and both full-game trace hashes](award-edge-case.json)

On `811260077`, seat 2 deferred the immediate award on road 24 in favor of road 65. It did acquire settlement 48, then took Longest Road three own turns later, but did not build the planned city there by the deadline. It lost with eight, while stock won after taking the immediate award. [Exact first actions, projected endpoint production, planned sequences and native scoring on these boards](screen-games.jsonl.gz)

## Independent replication of the fastest-two-point control

The original 96-board study favored stock by one win, whereas the 80-board terminal-value screen favored the unchanged historical control by four. We froze one additional stock-versus-control comparison on 96 fresh, equally balanced boards, retaining the terminal policy's original unused reserve. All 96 new physical layouts differ from the 5,293 historical and current registered layouts checked at freeze time. Their chance keys also differ from the auxiliary same-root continuations. [Frozen replication and thresholds](FAST-REPLICATION.md) · [Input identities and assignments](fast-replication-freeze.json)

| Separate panel | Stock wins | Fastest wins | Gained / lost stock wins | Peer stock → fastest | Mixed stock → fastest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original 96 boards | 23 | 22 | 0 / 1 | 6 → 6 of 48 | 17 → 16 of 48 |
| Later 80-board screen | 20 | 24 | 4 / 0 | 8 → 10 of 40 | 12 → 14 of 40 |
| Independent 96-board replication | 28 | 28 | 1 / 1 | 10 → 11 of 48 | 18 → 17 of 48 |

The replication changed behavior on 23 boards, including 21 award plans and two settlement-then-city plans. The difference in win rate was 0.00 percentage points (paired 95% interval −3.13 to +3.13, exact one-sided paired sign p = 0.75). The sole gain came against peers and the sole loss in the mixed field. The policy missed the independent release threshold. [Original experiment](../../v8-strategic-continuations/midgame/screen-summary.json) · [80-board screen](screen-summary.json) · [Replication results](fast-replication-summary.json) · [Board journal](fast-replication-games.jsonl.gz)

## What follows two points in championship games

Starting from each seat's first own turn at exactly four, five or six visible points, follow play until it gains two net visible points or the game ends. For a player who gained both directly by taking Longest Road, record whether a later event transferred the named award to another seat. The building group gained both points through cities or settlements. Mixed scoring routes and Army conversions have separate counts in the results. The same player may appear at more than one starting score, and several seats share a game. Each reconstruction matches the timing and route from the previous 105-game analysis. [Turn-by-turn recount](human.py) · [All families and starting totals](human-continuation.json)

| Starting visible points | Route delivering two points | Seats | Median own turns to gain two | Won the game | Road later transferred |
| ---: | --- | ---: | ---: | ---: | ---: |
| 4 | Direct Longest Road | 35 | 1 | 2 | 16 |
| 4 | Two buildings | 186 | 4 | 59 | — |
| 5 | Direct Longest Road | 41 | 1 | 15 | 14 |
| 5 | Two buildings | 96 | 4 | 35 | — |
| 6 | Direct Longest Road | 36 | 1 | 17 | 14 |
| 6 | Two buildings | 62 | 3.5 | 25 | — |

The four-point road cohort captured its points quickly and rarely won. At five points the two groups had almost identical winning shares. From six, the road cohort won 17/36 compared with 25/62 for buildings. These are conditional outcomes of choices players actually made. Their available alternatives, hidden points, production, and reason for pursuing an award differ. The public record can omit periods when a road award is neutral, so only subsequent transfers to a named holder are counted.

In game `-NrqMyIjUkStdkp6r89N`, seat 2 started a turn on five, took Longest Road one own turn later to reach seven, kept the named award for the rest of the game, and gained no further visible points. In game `-Nrq9cVho-e9C795F0Qz`, seat 3 went from five to seven through a city and settlement over four own turns. A rival already showed nine, yet seat 3 gained another visible point three own turns later and won. Hidden-card information and unrecorded legal alternatives prevent a direct comparison of those decisions. [Road game](https://twosheep.io/replay/-NrqMyIjUkStdkp6r89N) · [City and settlement game](https://twosheep.io/replay/-Nrq9cVho-e9C795F0Qz)

## The previously lost game

On board `811220013`, running the new policy from the beginning changed an earlier choice than the previous two-point planner. At four points on turn 36, stock built settlement 48, a 3:1 port. The new policy chose road 28 and then road 65, taking Longest Road on turn 40. It eventually acquired settlement 48 on turn 44 and finished with eight. Stock finished with ten. The previous fastest planner followed stock through turn 36, then changed its road on turn 40, finished with nine and lost. Both original complete traces reproduced. [Full-game root, projected continuations and native scoring actions](archive-case.json)

The new rule expected the settlement-first route to leave 3.67 resources of income per own turn and general 3:1 port access, compared with 3.22 and bank 4:1 after the award. Nevertheless, it estimated a six-own-turn finish via the award, versus eight through the settlement. Its projected continuation depended on then settling vertex 46 and upgrading vertex 22. In the next three own turns the live policy instead built settlement 48, with additional roads. The full-game result measures that actual controller. Projection beyond the named two-point route assumed further purchases it did not enforce.

To isolate the original turn 40, we also forced all three policies to follow stock through decision version 140. Both alternatives then chose road 28 toward edge 6. The new planner estimated the eventual settlement-first position would produce 4.56 resources per own turn with a further three turns to ten, compared with an award-first position producing 3.44 with four further turns to ten. Even so, the earlier award won its combined score by 0.773 turns, just above the 0.75 override threshold. Stock won the original game, and the alternatives lost. On four additional matched sets of future rolls and steals, stock won 3/4 and each alternative won 2/4. Two stock wins were lost and one stock loss became a win. All actions of the two alternatives matched across all five branches. These four futures share the same hands, deck and board at the decision. [Forced-root comparisons](archive-forks.json) · [Exact replay](archive_forks.py)

## Live purchases after the planned pair

Across the first four fresh terminal interventions and two independent futures per position, stock won 2/8 and the terminal planner won 3/8. Two losses became wins and one win became a loss. None reached two points strictly earlier than stock within the observation window. Only two boards in the full 80-board screen had interventions by both planners, and only one had the same first action at the same decision. The new planner found a finite route to ten for both alternatives at all ten changed roots, with a median modeled saving of 1.05 own turns. Win-rate and feasibility evidence remain distinct. [Alternate full-game continuations](forks.jsonl.gz) · [Root and follow-through counts](continuation-summary.json)

We tested a separate decision rule that tries to execute the first scoring purchase in the forecast after the exact two-point project completes. On the motivating board it replaced road 69 with the projected settlement 46 on turn 44. The focal player finished on nine, up from eight, and still lost. On the first four fresh intervention boards the completed project opened this decision twice. It also opened twice in eight alternate futures. No extra named purchase passed the live guards before the opportunity closed in those fresh games, so zero traces changed. More forceful commitment would be a different policy. A full-board estimate for this narrowly gated extension would need more qualifying decisions. [Frozen extension and eligibility](THIRD-POINT.md) · [Every native extra action and paired result](third-point.json)

## Reproduction

From the repository root, set the source path and use the existing Python environment. The full-board runner verifies its frozen policy, historical comparator, arena, seat assignments and baseline-tracked gameplay files. `study.py run --workers 3` regenerates the screen. `case` reproduces the motivating full game, and `forks` regenerates the extra fresh chance continuations. The fork comparison holds the original deck and history fixed through its decision and changes later dice and steals. [Whole-game runner and summary](study.py)

```sh
export PYTHONPATH=src:. PYTHONDONTWRITEBYTECODE=1
lane=docs/experiments/v8-routes-to-ten/midgame
.venv/bin/python "$lane/human.py" check
.venv/bin/python "$lane/study.py" replay
.venv/bin/python "$lane/award_edge_case.py" check
.venv/bin/python "$lane/archive_forks.py" check
.venv/bin/python "$lane/fast_replication.py" replay
.venv/bin/python "$lane/third_point.py" check
.venv/bin/python "$lane/diagnostics.py" check
```
